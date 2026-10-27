"""The evaluation adapter must preserve the existing export mapping and scope."""
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import tempfile
import io
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_export

spec = importlib.util.spec_from_file_location(
    'eval_fixture', Path(__file__).resolve().parents[2] / 'fixtures/synthetic-qq/make_fixture.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


class EvalExportTests(unittest.TestCase):
    def test_remote_output_volume_is_rejected_before_source_open(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(eval_export, '_drive_type', return_value=4):
                with self.assertRaisesRegex(ValueError, '^OUTPUT_SCOPE_INVALID$'):
                    eval_export.validate_output(Path(folder) / 'out.jsonl')

    def test_online_rows_preserve_sender_scope_and_message_ids(self):
        body = fixture.text('合成回复')
        rows = [(101, 1, b'u_synthetic_owner', fixture.GROUP, 7, fixture.GROUP,
                 int(fixture.SELF_UIN), fixture.EXPORTED_AT - 10, None, 'blob', body,
                 len(body), None, None),
                (102, 2, b'u_synthetic_peer', fixture.GROUP, 7, fixture.GROUP,
                 900000002, fixture.EXPORTED_AT - 9, None, 'blob', body, len(body), None, None),
                (103, 3, b'u_synthetic_peer2', fixture.GROUP, 7, fixture.GROUP,
                 900000003, fixture.EXPORTED_AT - 8, None, 'blob', body, len(body), None, None)]
        lines, summary = eval_export.convert_rows(rows, group=fixture.GROUP,
            self_id=fixture.SELF_UIN, end=fixture.EXPORTED_AT)
        messages = [json.loads(line) for line in lines[1:]]
        self.assertEqual([m['id'] for m in messages], ['101', '102', '103'])
        self.assertEqual([m['sender_scope'] for m in messages], ['self', 'third_party', 'third_party'])
        self.assertEqual(summary['emitted'], 3)

    def test_wrong_group_is_rejected_before_conversion(self):
        with self.assertRaisesRegex(ValueError, '^GROUP_MAPPING_CONFLICT$'):
            eval_export.convert_rows([(1, 1, b'u', 999, 7, 999, 1, 1, None,
                                      'null', None, None, None, None)],
                                     group=888, self_id='1', end=fixture.EXPORTED_AT)

    def test_decimal_group_config_accepts_integer_group_column(self):
        row = (101, 1, b'u_synthetic_owner', fixture.GROUP, 7, fixture.GROUP,
               int(fixture.SELF_UIN), fixture.EXPORTED_AT - 10, None, 'null', None,
               None, None, None)
        _, summary = eval_export.convert_rows([row], group=str(fixture.GROUP),
            self_id=fixture.SELF_UIN, end=fixture.EXPORTED_AT)
        self.assertEqual(summary['excluded_by_reason']['null_body'], 1)

    def test_callback_failure_is_fixed_code_and_closes_reader_without_output(self):
        state = {'closed': False}

        class Reader:
            stage = 'ready'

            def __init__(self, *args):
                pass

            def refresh(self, *, candidate_builder):
                candidate_builder([(1, 1, b'u', 999, 7, 999, 1, 1, None,
                                    'null', None, None, None, None)],
                                  group=888, self_id='1', end=fixture.EXPORTED_AT)

            def close(self):
                state['closed'] = True

        online = SimpleNamespace(load_config=lambda: ({}, None, None), OnlineReader=Reader)
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / 'out.jsonl'
            console = io.StringIO()
            with patch.dict(sys.modules, {'online_source': online}), \
                    patch('sys.stdin', io.StringIO('{"key":"synthetic-key"}\n')), \
                    patch('sys.stdout', console):
                self.assertEqual(eval_export.main(['--out', str(output)]), 1)
            diagnostic = json.loads(console.getvalue())
            self.assertEqual(diagnostic['code'], 'GROUP_MAPPING_CONFLICT')
            self.assertTrue(state['closed'])
            self.assertFalse(output.exists())
            self.assertNotIn('synthetic-key', console.getvalue())


if __name__ == '__main__':
    unittest.main()
