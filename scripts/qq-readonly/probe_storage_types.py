"""Bounded, approved-scope storage-type counts; never emits message values."""
import contextlib
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
import snapshot_source as source


def main():
    try:
        if len(sys.argv) != 2 or sys.stdin.isatty():
            raise ValueError()
        config_path = source.reader.inside(Path(sys.argv[1]), source.reader.ROOT)
        with config_path.open('r', encoding='utf-8-sig') as stream:
            cfg = json.load(stream, object_pairs_hook=source.qualification.exact_object)
        work = source.reader.inside(Path(cfg['work_dir']), source.reader.ROOT)
        key = source.qualification.key_from_stdin(sys.stdin.buffer)
        with source.reader.native_stderr_suppressed(), contextlib.ExitStack() as stack:
            messages, groups = [stack.enter_context(contextlib.closing(source.reader.open_readonly(
                work / name, key, source.reader.driver()))) for name in ('nt_msg.db', 'group_info.db')]
            key = None
            group = source.qualification.metadata.resolve_group(groups, cfg)
            counts = dict.fromkeys(('window_rows', 'blob_rows', 'null_rows', 'text_rows',
                                    'integer_rows', 'real_rows', 'empty_blob_rows', 'large_blob_rows'), 0)
            rows = messages.execute(
                'SELECT typeof([40800]),count(*),sum(length(CAST([40800] AS BLOB))=0),'
                'sum(length(CAST([40800] AS BLOB))>65536) FROM group_msg_table '
                'WHERE CAST([40021] AS TEXT)=? AND [40050]>=? AND [40050]<=? GROUP BY typeof([40800])',
                (group, cfg['end_epoch_seconds'] - 7 * source.reader.DAY, cfg['end_epoch_seconds']))
            for kind, number, empty, large in rows:
                if kind not in ('blob', 'null', 'text', 'integer', 'real') or not 0 <= number <= 100000:
                    raise ValueError()
                counts[kind + '_rows'] = number
                counts['window_rows'] += number
                if kind == 'blob':
                    counts['empty_blob_rows'], counts['large_blob_rows'] = empty or 0, large or 0
            print(json.dumps(counts))
        return 0
    except Exception:
        sys.stderr.write('DIAGNOSTIC_FAILED\n')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
