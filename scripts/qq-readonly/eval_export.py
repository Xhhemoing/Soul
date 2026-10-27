"""D124 local export of the already approved online group, using the existing reader.

No key discovery, SQL, schema or source selection is introduced here. The producer
passes a key over stdin; only the primary text is mapped by export_jsonl.
"""
import argparse
import json
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
import export_jsonl


def _drive_type(path):
    if os.name != 'nt':
        return 3
    import ctypes
    return ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor))


def validate_output(path):
    original = Path(path).absolute()
    output = original.resolve()
    repository = Path(__file__).resolve().parents[2]
    if (output.is_relative_to(repository) or not output.parent.is_dir()
            or str(output.anchor).startswith('\\\\') or _drive_type(output) != 3):
        raise ValueError('OUTPUT_SCOPE_INVALID')
    for parent in original.parents:
        if parent.is_symlink() or (hasattr(parent, 'is_junction') and parent.is_junction()):
            raise ValueError('OUTPUT_SCOPE_INVALID')
    if output.exists() or export_jsonl.summary_path(output).exists():
        raise ValueError('OUTPUT_EXISTS')
    return output


def convert_rows(rows, *, group, self_id, end):
    records = []
    for row in rows:
        if str(row[3]) != str(group) or row[5] not in (None, 0, '0', group, str(group), int(group)):
            raise ValueError('GROUP_MAPPING_CONFLICT')
        records.append({'kind': 'group', 'msg_id': row[0], 'peer': row[3],
                        'sender_uid': row[2], 'sender_uin': row[6], 'time': row[7],
                        'body_type': row[9], 'body': row[10], 'body_length': row[11]})
    return export_jsonl.convert(records, self_id, end)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Export the existing approved QQ online window locally.')
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    reader = None
    key = None
    stage = 'validate_output'
    try:
        output = validate_output(args.out)
        stage = 'load_reader'
        import online_source as online
        stage = 'read_key_frame'
        frame = json.loads(sys.stdin.readline(8192))
        if set(frame) != {'key'} or not isinstance(frame['key'], str):
            raise ValueError('KEY_FRAME_INVALID')
        key = frame.pop('key')
        stage = 'load_config'
        scope, source, dll = online.load_config()
        stage = 'create_reader'
        reader = online.OnlineReader(key, scope, source, dll)
        key = None
        captured = {}

        def capture(rows, **metadata):
            nonlocal stage
            stage = 'convert_primary_rows'
            try:
                captured['lines'], captured['summary'] = convert_rows(rows, **metadata)
            except Exception as error:
                # The online reader wraps callback failures; preserve the
                # original exception in memory for fixed-code diagnosis only.
                captured['error'] = error
                return {'export_state': 'failed'}
            return {'exported_rows': captured['summary']['emitted']}

        stage = 'refresh'
        reader.refresh(candidate_builder=capture)
        if 'error' in captured:
            raise captured['error']
        stage = 'write_outputs'
        export_jsonl.write_outputs(output, captured['lines'], captured['summary'])
        print(json.dumps({name: captured['summary'][name]
                          for name in ('source_rows', 'emitted', 'conversations')}))
        return 0
    except Exception as error:
        # Source paths, identifiers, driver errors and bodies never enter logs.
        code = str(error)
        if code not in {'GROUP_MAPPING_CONFLICT', 'ONLINE_READ_FAILED', 'INVALID_CONFIG',
                        'INVALID_PATH', 'SCHEMA_UNCONFIRMED', 'SELF_UNCONFIRMED',
                        'OUTPUT_EXISTS', 'OUTPUT_SCOPE_INVALID', 'KEY_FRAME_INVALID',
                        'MISSING_DEPENDENCY', 'READ_FAILED', 'TEXT_LIMIT', 'ROW_LIMIT',
                        'DUPLICATE_SOURCE_KEY', 'SENDER_SCOPE_CONFLICT', 'COUNT_MISMATCH'}:
            code = {TypeError: 'TYPE_ERROR', ValueError: 'VALUE_ERROR',
                    KeyError: 'KEY_ERROR', AttributeError: 'ATTRIBUTE_ERROR'}.get(type(error), 'UNCLASSIFIED')
        reader_stage = getattr(reader, 'stage', 'not_created')
        if reader_stage not in {'not_created', 'load_extension', 'bind_original_group',
                                'verify_current_group', 'read_original_nulls', 'read_current_window', 'ready'}:
            reader_stage = 'unknown'
        print(json.dumps({'failure': 'EVAL_EXPORT_FAILED', 'stage': stage,
                          'reader_stage': reader_stage, 'code': code}))
        return 1
    finally:
        key = None
        if reader is not None:
            reader.close()


if __name__ == '__main__':
    raise SystemExit(main())
