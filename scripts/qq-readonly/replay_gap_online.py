"""Author-only count adapter for the existing D117 encrypted reader (no refresh)."""
import contextlib
import io
import json
import os
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
import replay_gap_diagnostic as diagnostic

BASE_COUNTS = ('target_to_reference_seconds', 'c12_other_speakers', 'target_turn_rows',
               'target_turn_span_seconds', 'reference_turn_rows', 'reference_turn_span_seconds')
SOURCE_COUNTS = ('c12_excluded_rows', 'target_reference_excluded_rows')
REASONS = ('c12_excluded_by_reason', 'target_reference_excluded_by_reason')


def refuse():
    raise diagnostic.DiagnosticError('ADAPTER_INPUT_INVALID')


def _drive_type(root):
    if os.name != 'nt':
        refuse()
    import ctypes
    return ctypes.windll.kernel32.GetDriveTypeW(root)


def _path_attributes(path):
    return os.lstat(path).st_file_attributes


def preflight_paths(values, *, output_index=2):
    """No filesystem probes until every name and volume is local.

    Restrict this Windows author entry to explicit drive-absolute file names.
    Inspect each ancestor from the root, so a junction is rejected before any
    descendant is touched. Never resolve a path before this walk.
    """
    names = []
    for value in values:
        name = str(value).replace('/', '\\')
        if not re.match(r'^[A-Za-z]:\\', name):
            refuse()
        parts = name[3:].split('\\')
        for part in parts:
            if (not part or part in ('.', '..') or part.endswith((' ', '.'))
                    or re.search(r'[<>:"|?*\x00-\x1f]', part)
                    or re.fullmatch(r'(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?', part, re.IGNORECASE)):
                refuse()
        names.append(name[0].upper() + name[1:])
    for root in dict.fromkeys(name[:3] for name in names):
        if _drive_type(root) != 3:
            refuse()
    for index, name in enumerate(names):
        parts = name[3:].split('\\')
        ancestors = [name[:3]] + [name[:3] + '\\'.join(parts[:stop]) for stop in range(1, len(parts) + 1)]
        for position, ancestor in enumerate(ancestors):
            try:
                attributes = _path_attributes(ancestor)
            except FileNotFoundError:
                if index == output_index and position == len(ancestors) - 1:
                    continue
                refuse()
            if attributes & 0x400:
                refuse()
    return tuple(Path(name) for name in names)


def sanitize_results(results, *, source):
    """Closed output schema. The contact ordinal is discarded in memory."""
    if type(results) is not list or not 1 <= len(results) <= 100000:
        refuse()
    fields = {'case_id', *BASE_COUNTS}
    if source:
        fields.update((*SOURCE_COUNTS, *REASONS, 'quote_classification'))
    clean, seen = [], set()
    for result in results:
        if type(result) is not dict or set(result) not in (fields, fields | {'contact_id'}):
            refuse()
        if 'contact_id' in result and (type(result['contact_id']) is not str
                                       or not re.fullmatch('c_[a-z]{1,8}', result['contact_id'])):
            refuse()
        case = result['case_id']
        if type(case) is not str or not re.fullmatch(r'reply-[1-9][0-9]{0,9}', case) or case in seen:
            refuse()
        seen.add(case)
        row = {name: result[name] for name in fields}
        for name in (*BASE_COUNTS, *(SOURCE_COUNTS if source else ())):
            value = row[name]
            maximum = diagnostic.export_jsonl.MAX_EPOCH if name.endswith('seconds') else 100000
            if type(value) is not int or not 0 <= value <= maximum:
                refuse()
        if row['target_to_reference_seconds'] < 1 or min(row['target_turn_rows'], row['reference_turn_rows']) < 1:
            refuse()
        if source:
            for name, total in zip(REASONS, SOURCE_COUNTS):
                values = row[name]
                if (type(values) is not dict or not set(values) <= set(diagnostic.export_jsonl.EXCLUDED_REASONS)
                        or any(type(v) is not int or not 0 <= v <= 100000 for v in values.values())
                        or sum(values.values()) != row[total]):
                    refuse()
            quotes = row['quote_classification']
            if (type(quotes) is not dict or set(quotes) != set(diagnostic.QUOTE_CLASSES)
                    or any(type(v) is not int or not 0 <= v <= 100000 for v in quotes.values())
                    or sum(quotes.values()) != row['reference_turn_rows']):
                refuse()
        clean.append(row)
    return clean


def validate_scope(args, scope):
    if (type(args.group) is not int or args.group <= 0
            or diagnostic.export_jsonl._account_id(args.self_uin) != args.self_uin
            or args.self_uin != scope.get('self_account_id')
            or type(args.start) is not int or type(args.end) is not int
            or not 1 <= args.start <= args.end <= diagnostic.export_jsonl.MAX_EPOCH
            or type(scope.get('start_epoch_seconds')) is not int
            or type(scope.get('end_epoch_seconds')) is not int
            or (args.start, args.end) != (scope['start_epoch_seconds'], scope['end_epoch_seconds'])):
        refuse()
    diagnostic.validate_partitions(args.partitions)


def online_counts(args, export_path, replay_path, key, *, online=None):
    """Injection is for synthetic tests; production imports only the existing reader."""
    export_path, replay_path = preflight_paths((export_path, replay_path), output_index=None)
    if online is None:
        import online_source as online
    scope, source, dll = online.load_config()
    validate_scope(args, scope)
    reader = None
    try:
        reader = online.OnlineReader(key, scope, source, dll)
        key = None
        with online.legacy.reader.native_stderr_suppressed():
            work = online.legacy.reader.inside(Path(scope['work_dir']), online.ROOT)
            with contextlib.closing(online.legacy.reader.open_readonly(work / 'group_info.db', reader._key, reader.api)) as original:
                approved = online.legacy.qualification.metadata.resolve_group(original, scope)
            if str(approved) != str(args.group):
                raise diagnostic.DiagnosticError('GROUP_MAPPING_CONFLICT')
            with reader.connect('group_info.db') as current:
                group = online.legacy.qualification.metadata.resolve_group(current, scope)
                if str(group) != str(approved):
                    raise diagnostic.DiagnosticError('GROUP_MAPPING_CONFLICT')
            with reader.connect('nt_msg.db') as db:
                db.execute('BEGIN')
                try:
                    results = diagnostic.diagnose_connection(db, export_path, replay_path,
                        group=args.group, self_uin=args.self_uin, start=args.start,
                        end=args.end, partitions=args.partitions)
                finally:
                    if db.in_transaction:
                        db.execute('ROLLBACK')
        return sanitize_results(results, source=True)
    finally:
        key = None
        if reader is not None:
            reader.close()


def main(argv=None):
    try:
        parser = diagnostic.Parser(description=__doc__, allow_abbrev=False)
        modes = parser.add_subparsers(dest='mode', required=True, parser_class=diagnostic.Parser)
        for mode in ('replay', 'online'):
            sub = modes.add_parser(mode, allow_abbrev=False)
            for name in ('export', 'replay', 'out'):
                sub.add_argument('--' + name, required=True)
            if mode == 'online':
                for name in ('group', 'start', 'end'):
                    sub.add_argument('--' + name, required=True, type=int)
                sub.add_argument('--self-uin', required=True)
                sub.add_argument('--partition', required=True, action='append')
        args = parser.parse_args(argv)
        # All explicit names/volumes precede any target probe, metadata or key.
        export_path, replay_path, out = preflight_paths((args.export, args.replay, args.out))
        out = diagnostic.local_path(out, output=True)
        export_path, replay_path = diagnostic.local_path(export_path), diagnostic.local_path(replay_path)
        # Read metadata before loading private configuration or consuming a key.
        _, cases = diagnostic.metadata(export_path, replay_path)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            if args.mode == 'replay':
                results = sanitize_results([diagnostic.replay_counts(case) for case in cases], source=False)
            else:
                args.partitions = diagnostic.parse_partitions(args.partition)
                frame = json.loads(sys.stdin.readline(8192))
                if type(frame) is not dict or set(frame) != {'key'} or type(frame['key']) is not str or not frame['key']:
                    refuse()
                key = frame.pop('key')
                try:
                    results = online_counts(args, export_path, replay_path, key)
                finally:
                    key = None
        payload = ''.join(json.dumps(row, ensure_ascii=True, sort_keys=True) + '\n' for row in results)
        with out.open('x', encoding='utf-8', newline='\n') as stream:
            stream.write(payload)
        print(json.dumps({'status': 'DIAGNOSTIC_OK', 'cases': len(results)}))
        return 0
    except Exception:
        print(json.dumps({'status': 'DIAGNOSTIC_FAILED'}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
