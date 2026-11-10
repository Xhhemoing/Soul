"""Explicit-path local count-only replay diagnostics; see replay_gap_diagnostic.md."""
import argparse
import ast
from collections import Counter
from contextlib import closing
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from types import SimpleNamespace

sys.dont_write_bytecode = True
import cached_body
import export_jsonl
import message_coverage

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
MAX_JSON_BYTES = 64 * 1024 * 1024
QUOTE_CLASSES = ('position_target', 'c12_other', 'earlier_export', 'excluded_row', 'unresolved', 'no_quote')


class DiagnosticError(Exception):
    """Only fixed codes raised by this module are exposed."""


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise DiagnosticError('ARGUMENTS_INVALID')


def local_path(value, *, output=False):
    original = Path(value).absolute()
    if str(original).startswith(('\\\\', '//')):
        raise DiagnosticError('OUTPUT_LOCATION_REFUSED' if output else 'INPUT_LOCATION_REFUSED')
    for part in (original, *original.parents):
        if part.exists() or part.is_symlink():
            stat = part.lstat()
            if part.is_symlink() or getattr(stat, 'st_file_attributes', 0) & 0x400:
                raise DiagnosticError('OUTPUT_LOCATION_REFUSED' if output else 'INPUT_LOCATION_REFUSED')
    path = original.resolve()
    if os.name == 'nt':
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) != 3:
            raise DiagnosticError('OUTPUT_LOCATION_REFUSED' if output else 'INPUT_LOCATION_REFUSED')
    if output:
        if path == REPO or REPO in path.parents or not path.parent.is_dir():
            raise DiagnosticError('OUTPUT_LOCATION_REFUSED')
        if path.exists():
            raise DiagnosticError('OUTPUT_EXISTS')
    elif not path.is_file():
        raise DiagnosticError('INPUT_NOT_READABLE')
    return path


def json_lines(path):
    if path.stat().st_size > MAX_JSON_BYTES:
        raise DiagnosticError('INPUT_LIMIT')
    def exact(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise DiagnosticError('INPUT_INVALID')
            result[key] = value
        return result
    with path.open(encoding='utf-8-sig') as stream:
        rows = [json.loads(line, object_pairs_hook=exact) for line in stream if line.strip()]
    if len(rows) > 100001 or any(type(row) is not dict for row in rows):
        raise DiagnosticError('INPUT_LIMIT')
    return rows


def anonymous(index):
    result = ''
    while True:
        result = chr(97 + index % 26) + result
        index = index // 26 - 1
        if index < 0:
            return result


def metadata(export_path, replay_path):
    lines = json_lines(export_path)
    if not lines or lines[0].get('format') != 'soul-import-v1' or lines[0].get('version') != 1:
        raise DiagnosticError('INPUT_INVALID')
    rows, seen, scopes = [], set(), {}
    for original in lines[1:]:
        keys = ('id', 'occurred_at', 'sender_scope', 'conversation_id', 'sender_id')
        if original.get('type') != 'message' or any(type(original.get(k)) is not str or not original[k] for k in keys):
            raise DiagnosticError('INPUT_INVALID')
        row = {key: original[key] for key in keys}
        key = (row['conversation_id'], row['id'])
        if key in seen or row['sender_scope'] not in ('self', 'third_party'):
            raise DiagnosticError('INPUT_INVALID')
        seen.add(key)
        if row['sender_id'] in scopes and scopes[row['sender_id']] != row['sender_scope']:
            raise DiagnosticError('INPUT_INVALID')
        scopes[row['sender_id']] = row['sender_scope']
        instant = datetime.fromisoformat(row['occurred_at'].replace('Z', '+00:00'))
        if instant.tzinfo is None or instant.timestamp() != int(instant.timestamp()):
            raise DiagnosticError('INPUT_INVALID')
        row['time'] = int(instant.timestamp())
        rows.append(row)
    rows.sort(key=lambda row: (row['time'], row['conversation_id'], row['id']))
    contacts = {name: 'c_' + anonymous(index) for index, name in enumerate(sorted({r['conversation_id'] for r in rows}))}
    lookup = {}
    for index, row in enumerate(rows):
        row['contact_id'] = contacts[row['conversation_id']]
        lookup['m_' + anonymous(index)] = row
    cases, case_ids = [], set()
    for case in json_lines(replay_path):
        if not re.fullmatch(r'reply-[1-9][0-9]{0,9}', case.get('case_id', '')) or case['case_id'] in case_ids:
            raise DiagnosticError('CASE_MAPPING_INVALID')
        case_ids.add(case['case_id'])
        context = case.get('context')
        if type(context) is not list or not 1 <= len(context) <= 12:
            raise DiagnosticError('CASE_MAPPING_INVALID')
        def resolve(ids):
            if type(ids) is not list or not ids or any(type(i) is not str or i not in lookup for i in ids):
                raise DiagnosticError('CASE_MAPPING_INVALID')
            selected = [lookup[i] for i in ids]
            if len(set(ids)) != len(ids) or len({r['sender_id'] for r in selected}) != 1:
                raise DiagnosticError('CASE_MAPPING_INVALID')
            if any(r['contact_id'] != case.get('contact_id') for r in selected):
                raise DiagnosticError('CASE_MAPPING_INVALID')
            if [r['time'] for r in selected] != sorted(r['time'] for r in selected):
                raise DiagnosticError('CASE_MAPPING_INVALID')
            return selected
        turns = []
        used = set()
        for turn in context:
            selected = resolve(turn.get('message_ids'))
            if (turn.get('sender_id') != selected[0]['sender_id'] or
                    turn.get('is_owner') is not (selected[0]['sender_scope'] == 'self') or
                    turn.get('timestamp') != selected[0]['time'] or turn.get('last_timestamp') != selected[-1]['time']):
                raise DiagnosticError('CASE_MAPPING_INVALID')
            if used.intersection(turn['message_ids']) or turns and turns[-1][-1]['time'] >= selected[0]['time']:
                raise DiagnosticError('CASE_MAPPING_INVALID')
            used.update(turn['message_ids'])
            turns.append(selected)
        reference = resolve(case.get('reference_ids'))
        if used.intersection(case['reference_ids']) or reference[0]['sender_scope'] != 'self':
            raise DiagnosticError('CASE_MAPPING_INVALID')
        target = turns[-1]
        if target[0]['sender_scope'] == 'self' or target[-1]['time'] >= reference[0]['time'] or case.get('as_of') != reference[0]['time']:
            raise DiagnosticError('CASE_MAPPING_INVALID')
        cases.append({'case_id': case['case_id'], 'turns': turns, 'target': target,
                      'reference': reference, 'conversation': target[0]['conversation_id']})
    if not cases:
        raise DiagnosticError('CASE_MAPPING_INVALID')
    return rows, cases


def replay_counts(case):
    target, reference = case['target'], case['reference']
    others = {row['sender_id'] for turn in case['turns'] for row in turn
              if row['sender_scope'] != 'self' and row['sender_id'] != target[0]['sender_id']}
    return {'case_id': case['case_id'],
            # The export's own ordinal (c_a, ...), already checked against the replay case; never a digest of the source id.
            'contact_id': target[0]['contact_id'],
            'target_to_reference_seconds': reference[0]['time'] - target[-1]['time'],
            'c12_other_speakers': len(others), 'target_turn_rows': len(target),
            'target_turn_span_seconds': target[-1]['time'] - target[0]['time'],
            'reference_turn_rows': len(reference),
            'reference_turn_span_seconds': reference[-1]['time'] - reference[0]['time']}


def _load_selected(filename, functions, literals, namespace):
    """Read repository source, execute function definitions only; never module imports."""
    tree = ast.parse((HERE / filename).read_text(encoding='utf-8-sig'))
    selected, found = [], set()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in functions:
            if node.name in found or node.decorator_list or node.returns is not None:
                raise DiagnosticError('SOURCE_ADAPTER_CHANGED')
            defaults = [*node.args.defaults, *(v for v in node.args.kw_defaults if v is not None)]
            if any(not isinstance(default, ast.Constant) for default in defaults):
                raise DiagnosticError('SOURCE_ADAPTER_CHANGED')
            if any(arg.annotation is not None for arg in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)):
                raise DiagnosticError('SOURCE_ADAPTER_CHANGED')
            selected.append(node)
            found.add(node.name)
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in literals:
                if name in found:
                    raise DiagnosticError('SOURCE_ADAPTER_CHANGED')
                try:
                    namespace[name] = ast.literal_eval(node.value)
                except (ValueError, TypeError):
                    raise DiagnosticError('SOURCE_ADAPTER_CHANGED') from None
                found.add(name)
    if found != set(functions) | set(literals):
        raise DiagnosticError('SOURCE_ADAPTER_CHANGED')
    exec(compile(ast.Module(body=selected, type_ignores=[]), filename, 'exec'), namespace)
    return namespace


def load_source_functions():
    # _select_rows needs only this schema reader. No legacy discovery or reader runs.
    def columns(db, table):
        if table != 'group_msg_table':
            raise DiagnosticError('SOURCE_SCHEMA_UNCONFIRMED')
        return {str(row[1]) for row in db.execute('PRAGMA table_info(group_msg_table)')}
    source = _load_selected('online_source.py', {'fail', '_identity', '_select_rows'}, set(),
                            {'OnlineError': DiagnosticError,
                             'legacy': SimpleNamespace(qualification=SimpleNamespace(metadata=SimpleNamespace(columns=columns)))})
    quote = _load_selected('quote_probe.py', {'_single', '_structure', '_direct_text_count', 'inspect_blob'},
                          {'_REFERENCE', '_KNOWN', '_STRUCTURE'},
                          {'MAX_BYTES': message_coverage.MAX_BYTES, 'MAX_SEGMENTS': message_coverage.MAX_SEGMENTS,
                           '_DecodeError': message_coverage._DecodeError, '_fields': message_coverage._fields,
                           '_valid_expected': cached_body._valid_expected})
    if type(quote['_REFERENCE']) is not dict or type(quote['_KNOWN']) is not set or type(quote['_STRUCTURE']) is not tuple:
        raise DiagnosticError('SOURCE_ADAPTER_CHANGED')
    # This inventory is the adapter for _structure's non-literal tuple expression.
    quote['_FIELD_COUNTS'] = tuple(name + '_' + state for name in quote['_REFERENCE']
                                    for state in ('missing', 'match', 'conflict', 'invalid')) + ('id_unavailable',)
    return SimpleNamespace(select=source['_select_rows'], identity=source['_identity'], inspect=quote['inspect_blob'])


def mapped_record(row, self_uin):
    return export_jsonl.map_record({'kind': 'group', 'msg_id': row[0], 'sender_uid': row[2],
                                   'peer': row[3], 'sender_uin': row[6], 'time': row[7],
                                   'body_type': row[9], 'body': row[10], 'body_length': row[11]}, self_uin)


def quote_class(db, host, case, exported_metadata, adapter, self_uin):
    # Structural detection must not promote a bare 40850 or quoted text into a binding.
    try:
        is_quote = any(n == 40800 and w == 2 and any(tag == 45002 and wire == 0 and value == 7
                       for tag, wire, value in message_coverage._fields(raw))
                       for n, w, raw in message_coverage._fields(host[10] or b''))
    except (message_coverage._DecodeError, TypeError, ValueError):
        return 'unresolved'
    if not is_quote and host[8] in (None, 0):
        return 'no_quote'
    if not is_quote or type(host[8]) is not int or host[8] <= 0 or type(host[4]) not in (str, int):
        return 'unresolved'
    kind = 'text' if type(host[4]) is str else 'integer'
    matches = list(db.execute('SELECT [40001] FROM group_msg_table WHERE [40021] IN (?,?) '
                             'AND typeof([40027])=? AND [40027]=? AND [40003]=? LIMIT 2',
                             (str(host[3]), int(host[3]), kind, host[4], host[8])))
    if len(matches) != 1:
        return 'unresolved'
    candidates = adapter.select(db, host[3], 0, 0, identities=[matches[0][0]])
    if len(candidates) != 1:
        return 'unresolved'
    candidate = candidates[0]
    expected = adapter.identity(candidate)
    if (expected is None or candidate[7] >= host[7] or candidate[7] >= case['reference'][0]['time']
            or type(candidate[13]) is not int):
        return 'unresolved'
    counts = adapter.inspect(host[10], expected, reference_id=candidate[13])
    if (counts['quote_elements'] != 1 or counts['complete_reference_metadata_elements'] != 1
            or counts['unknown_fields'] or counts['malformed_blobs']):
        return 'unresolved'
    ident = str(candidate[0])
    message, reason, _ = mapped_record(candidate, self_uin)
    exported = exported_metadata.get((case['conversation'], ident))
    if exported is not None and (message is None or candidate[7] != exported['time']
                                 or message['sender_id'] != exported['sender_id']
                                 or message['sender_scope'] != exported['sender_scope']):
        return 'unresolved'
    if ident in {r['id'] for r in case['target']}:
        return 'position_target'
    if ident in {r['id'] for turn in case['turns'] for r in turn}:
        return 'c12_other'
    if exported is not None:
        return 'earlier_export'
    return 'excluded_row' if message is None and reason in export_jsonl.EXCLUDED_REASONS else 'unresolved'


def validate_partitions(values):
    if type(values) not in (list, tuple) or not 1 <= len(values) <= 32:
        raise DiagnosticError('PARTITIONS_INVALID')
    seen = set()
    for value in values:
        if not (type(value) is int and -(2**63) <= value < 2**63 or
                type(value) is str and 1 <= len(value) <= 64 and value.isascii() and value.isdecimal()):
            raise DiagnosticError('PARTITIONS_INVALID')
        key = (type(value), value)
        if key in seen:
            raise DiagnosticError('PARTITIONS_INVALID')
        seen.add(key)
    return tuple(values)


def parse_partitions(tokens):
    values = []
    for token in tokens:
        kind, separator, value = token.partition(':')
        if separator and kind == 'integer' and re.fullmatch(r'-?(0|[1-9][0-9]{0,18})', value):
            values.append(int(value))
        elif separator and kind == 'text':
            values.append(value)
        else:
            raise DiagnosticError('PARTITIONS_INVALID')
    return validate_partitions(values)


class ScopedSelector:
    """Read-only execute adapter for the unchanged _select_rows SQL shapes.

    SQLite affinity can widen IN comparisons. Apply typed predicates in SQL,
    before SQLite returns a body, for both time-window and identity lookups.
    Every body SELECT also receives the original window, including point queries.
    Only the known schema query, row projection and typed seq lookup are allowed.
    """
    _ORDER = 'ORDER BY [40050],[40001] LIMIT 100001'
    _SEQ_QUERY = ('SELECT [40001] FROM group_msg_table WHERE [40021] IN (?,?) '
                  'AND typeof([40027])=? AND [40027]=? AND [40003]=? LIMIT 2')
    _PROJECTION = ('SELECT [40001],[40003],CAST([40020] AS BLOB),[40021],[40027],[40030],'
                   '[40033],[40050],[40850],typeof([40800]),CASE WHEN length(CAST([40800] AS BLOB))'
                   '<=65536 THEN CAST([40800] AS BLOB) ELSE NULL END,length(CAST([40800] AS BLOB)),')
    _FROM = ' FROM group_msg_table WHERE [40021] IN (?,?) '
    _TAIL = re.compile(r'(?P<partition>AND \[40027\] IN \((?:\?,){0,31}\?\) )?'
                       r'(?P<selector>AND \[40050\]>=\? AND \[40050\]<=\? |'
                       r'AND \[40001\] IN \((?:\?,){0,399}\?\) )'
                       + re.escape(_ORDER))

    def __init__(self, db, *, group, partitions, start, end):
        self.db, self.group, self.start, self.end = db, group, start, end
        self.partitions = validate_partitions(partitions)
        self.allowed = {(type(value), value) for value in self.partitions}
        cache = ("CASE WHEN typeof([40900])='blob' AND length([40900])<=65536 "
                 'THEN [40900] ELSE NULL END')
        reference = "CASE WHEN typeof([40006])='integer' THEN [40006] END"
        self.prefixes = tuple(self._PROJECTION + cached + ',' + ref + self._FROM
                              for cached in ('NULL', cache) for ref in ('NULL', reference))

    def execute(self, query, parameters=()):
        if type(query) is not str or type(parameters) not in (tuple, list):
            raise DiagnosticError('SOURCE_QUERY_REFUSED')
        parameters = tuple(parameters)
        if query == 'PRAGMA table_info(group_msg_table)' and not parameters:
            return self.db.execute(query)
        if (len(parameters) < 2 or type(parameters[0]) is not str or type(parameters[1]) is not int
                or parameters[:2] != (str(self.group), self.group)):
            raise DiagnosticError('SOURCE_QUERY_REFUSED')
        if query == self._SEQ_QUERY:
            if (len(parameters) != 5 or (type(parameters[3]), parameters[3]) not in self.allowed
                    or parameters[2] != ('integer' if type(parameters[3]) is int else 'text')
                    or type(parameters[4]) is not int or parameters[4] <= 0):
                raise DiagnosticError('SOURCE_QUERY_REFUSED')
            return self.db.execute(query, parameters)
        prefix = next((value for value in self.prefixes if query.startswith(value)), None)
        match = self._TAIL.fullmatch(query[len(prefix):]) if prefix is not None else None
        if match is None or query.count('?') != len(parameters):
            raise DiagnosticError('SOURCE_QUERY_REFUSED')
        partition_count = (match['partition'] or '').count('?')
        if any((type(value), value) not in self.allowed for value in parameters[2:2 + partition_count]):
            raise DiagnosticError('SOURCE_QUERY_REFUSED')
        selected = parameters[2 + partition_count:]
        if match['selector'].startswith('AND [40050]'):
            if selected != (self.start, self.end) or any(type(value) is not int for value in selected):
                raise DiagnosticError('SOURCE_QUERY_REFUSED')
        elif not selected or any(type(value) is not int for value in selected):
            raise DiagnosticError('SOURCE_QUERY_REFUSED')
        typed = 'AND (' + ' OR '.join('(typeof([40027])=? AND [40027]=?)' for _ in self.partitions) + ') '
        typed_parameters = tuple(item for value in self.partitions
                                 for item in ('integer' if type(value) is int else 'text', value))
        bounded = query[:-len(self._ORDER)] + typed + 'AND [40050]>=? AND [40050]<=? ' + self._ORDER
        return self.db.execute(bounded, parameters + typed_parameters + (self.start, self.end))


def source_counts(db, rows, cases, args):
    if db.execute('PRAGMA query_only').fetchone() != (1,):
        raise DiagnosticError('DB_CONNECTION_NOT_READ_ONLY')
    adapter = load_source_functions()
    partitions = validate_partitions(args.partitions)
    scoped = ScopedSelector(db, group=args.group, partitions=partitions, start=args.start, end=args.end)
    source = adapter.select(scoped, args.group, args.start, args.end, partitions=partitions)
    allowed = {(type(value), value) for value in partitions}
    if any((type(row[4]), row[4]) not in allowed for row in source):
        # Defensive result check in addition to the SQL predicate, never its substitute.
        raise DiagnosticError('SOURCE_PARTITION_CONFLICT')
    by_id = {str(row[0]): row for row in source}
    exported_metadata = {(row['conversation_id'], row['id']): row for row in rows}
    reasons = {}
    for row in source:
        message, reason, _ = mapped_record(row, args.self_uin)
        if message is None:
            reasons[row[0]] = reason
    results = []
    for case in cases:
        if case['conversation'] != 'qq:group:' + str(args.group):
            raise DiagnosticError('CASE_MAPPING_INVALID')
        for row in [r for turn in case['turns'] for r in turn] + case['reference']:
            actual = by_id.get(row['id'])
            if actual is None:
                raise DiagnosticError('SOURCE_CASE_CHANGED')
            message, _, _ = mapped_record(actual, args.self_uin)
            if (message is None or actual[7] != row['time'] or message['sender_id'] != row['sender_id']
                    or message['sender_scope'] != row['sender_scope']):
                raise DiagnosticError('SOURCE_CASE_CHANGED')
        first, target, reference = case['turns'][0][0]['time'], case['target'][-1]['time'], case['reference'][0]['time']
        context_reasons = Counter(reasons[r[0]] for r in source if r[0] in reasons and first <= r[7] <= target)
        gap_reasons = Counter(reasons[r[0]] for r in source if r[0] in reasons and target < r[7] < reference)
        quotes = dict.fromkeys(QUOTE_CLASSES, 0)
        for row in case['reference']:
            quotes[quote_class(scoped, by_id[row['id']], case, exported_metadata, adapter, args.self_uin)] += 1
        results.append(replay_counts(case) | {'c12_excluded_rows': sum(context_reasons.values()),
                       'c12_excluded_by_reason': dict(sorted(context_reasons.items())),
                       'target_reference_excluded_rows': sum(gap_reasons.values()),
                       'target_reference_excluded_by_reason': dict(sorted(gap_reasons.items())),
                       'quote_classification': quotes})
    return results


def diagnose_connection(db, export_path, replay_path, *, group, self_uin, start, end, partitions):
    """Count using an explicitly supplied, already-opened query_only connection.

    The caller owns its driver, source authorization, key handling and lifetime.
    No configuration or key is discovered here. An existing transaction is kept;
    otherwise this function owns and rolls back one read transaction. This entry
    can be used by an existing SQLCipher caller but has only plain SQLite tests.
    """
    if (type(group) is not int or group <= 0 or type(start) is not int or type(end) is not int
            or not 1 <= start <= end <= export_jsonl.MAX_EPOCH or export_jsonl._account_id(self_uin) != self_uin):
        raise DiagnosticError('ARGUMENTS_INVALID')
    rows, cases = metadata(local_path(export_path), local_path(replay_path))
    args = SimpleNamespace(group=group, self_uin=self_uin, start=start, end=end,
                           partitions=validate_partitions(partitions))
    own = not db.in_transaction
    if own:
        db.execute('BEGIN')
    try:
        return source_counts(db, rows, cases, args)
    finally:
        if own and db.in_transaction:
            db.execute('ROLLBACK')


def main(argv=None):
    try:
        parser = Parser(description=__doc__, allow_abbrev=False)
        modes = parser.add_subparsers(dest='mode', required=True, parser_class=Parser)
        for mode in ('replay', 'source'):
            sub = modes.add_parser(mode, allow_abbrev=False)
            for key in ('replay', 'export', 'out'):
                sub.add_argument('--' + key, required=True)
            if mode == 'source':
                for key in ('db', 'self-uin'):
                    sub.add_argument('--' + key, required=True)
                for key in ('group', 'start', 'end'):
                    sub.add_argument('--' + key, required=True, type=int)
                sub.add_argument('--partition', required=True, action='append',
                                 help='original typed selector; integer:2 or text:2; repeat for each partition')
        args = parser.parse_args(argv)
        out = local_path(args.out, output=True)
        rows, cases = metadata(local_path(args.export), local_path(args.replay))
        if args.mode == 'source':
            if args.group <= 0 or not 1 <= args.start <= args.end <= export_jsonl.MAX_EPOCH or export_jsonl._account_id(args.self_uin) != args.self_uin:
                raise DiagnosticError('ARGUMENTS_INVALID')
            db_path = local_path(args.db)
            args.partitions = parse_partitions(args.partition)
            try:
                with closing(sqlite3.connect(db_path.as_uri() + '?mode=ro', uri=True, isolation_level=None)) as db:
                    db.execute('PRAGMA query_only=ON')
                    db.execute('BEGIN')
                    try:
                        results = source_counts(db, rows, cases, args)
                    finally:
                        db.execute('ROLLBACK')
            except sqlite3.Error:
                raise DiagnosticError('SOURCE_NOT_READABLE') from None
        else:
            results = [replay_counts(case) for case in cases]
        with out.open('x', encoding='utf-8', newline='\n') as stream:
            for result in results:
                stream.write(json.dumps(result, ensure_ascii=True, sort_keys=True) + '\n')
        print('DIAGNOSTIC_OK')
        return 0
    except DiagnosticError as error:
        # All messages originate from fixed local codes, never source exceptions.
        code = str(error)
        print('DIAGNOSTIC_FAILED ' + (code if re.fullmatch('[A-Z_]+', code) else 'INPUT_INVALID'), file=sys.stderr)
        return 1
    except Exception:
        print('DIAGNOSTIC_FAILED INPUT_INVALID', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
