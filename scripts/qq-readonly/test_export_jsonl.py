"""Synthetic DS-001 checks for export_jsonl; no QQ source, key or real data."""
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import export_jsonl as export

FIXTURE = HERE.parents[1] / 'fixtures' / 'synthetic-qq'
_spec = importlib.util.spec_from_file_location('ds001_make_fixture', FIXTURE / 'make_fixture.py')
make_fixture = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(make_fixture)


class ExportJsonlTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='ds001-')
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.db_path = make_fixture.build(self.dir / 'ds001.db')

    def run_cli(self, out):
        return export.main(['--db', str(self.db_path), '--self-uin', make_fixture.SELF_UIN,
                            '--out', str(out), '--exported-at', str(make_fixture.EXPORTED_AT)])

    def test_output_matches_expected_bytes_and_summary(self):
        out = self.dir / 'out.jsonl'
        self.assertEqual(self.run_cli(out), 0)
        self.assertEqual(out.read_bytes(), (FIXTURE / 'expected.jsonl').read_bytes())
        self.assertEqual(export.summary_path(out).read_bytes(),
                         (FIXTURE / 'expected.summary.json').read_bytes())
        summary = json.loads(export.summary_path(out).read_text(encoding='utf-8'))
        self.assertEqual((summary['source_rows'], summary['emitted'], summary['conversations']), (12, 7, 2))
        self.assertEqual({k: v for k, v in summary['excluded_by_reason'].items() if v},
                         {'bad_time': 2, 'null_body': 1, 'gray_tip_or_recalled': 1, 'media_only': 1})
        self.assertEqual(summary['emitted_partial'],
                         {'dropped_non_text_elements': 1, 'dropped_quote_reference': 1,
                          'dropped_unknown_fields': 1})

    def test_summary_has_no_text_names_or_account_ids(self):
        out = self.dir / 'out.jsonl'
        self.assertEqual(self.run_cli(out), 0)
        sidecar = export.summary_path(out).read_text(encoding='utf-8')
        for secret in (make_fixture.SELF_UIN, make_fixture.SELF_UID, make_fixture.ALICE,
                       make_fixture.BOB, str(make_fixture.GROUP), '爬山', 'u_synthetic'):
            self.assertNotIn(secret, sidecar)

    def test_repeated_export_is_identical(self):
        first, second = self.dir / 'a.jsonl', self.dir / 'b.jsonl'
        self.assertEqual(self.run_cli(first), 0)
        self.assertEqual(self.run_cli(second), 0)
        self.assertEqual(first.read_bytes(), second.read_bytes())
        self.assertEqual(export.summary_path(first).read_bytes(), export.summary_path(second).read_bytes())

    def test_existing_output_or_sidecar_is_never_overwritten(self):
        out = self.dir / 'out.jsonl'
        out.write_bytes(b'keep')
        self.assertEqual(self.run_cli(out), 1)
        self.assertEqual(out.read_bytes(), b'keep')
        self.assertFalse(export.summary_path(out).exists())
        other = self.dir / 'other.jsonl'
        export.summary_path(other).write_bytes(b'keep')
        self.assertEqual(self.run_cli(other), 1)
        self.assertFalse(other.exists())
        self.assertEqual(export.summary_path(other).read_bytes(), b'keep')
        self.assertEqual(sorted(p.name for p in self.dir.glob('.qq-export-*')), [])

    def test_source_is_opened_read_only_and_unchanged(self):
        before = self.db_path.read_bytes()
        self.assertEqual(self.run_cli(self.dir / 'out.jsonl'), 0)
        self.assertEqual(self.db_path.read_bytes(), before)

    def test_bad_time_is_excluded_never_filled(self):
        record = {'kind': 'group', 'msg_id': 1, 'peer': 5, 'sender_uid': b'u_x', 'sender_uin': 2,
                  'body_type': 'blob', 'body': make_fixture.text('x'), 'body_length': 10}
        for bad in (None, 0, -5, '1761300000', 1761300000.0, 253402300800):
            message, reason, _ = export.map_record({**record, 'time': bad}, '1')
            self.assertIsNone(message)
            self.assertEqual(reason, 'bad_time')
        message, reason, _ = export.map_record({**record, 'time': 1761300000}, '1')
        self.assertEqual(message['occurred_at'], '2025-10-24T10:00:00Z')

    def test_unknown_schema_is_refused(self):
        db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(db.close)
        db.execute('CREATE TABLE group_msg_table ([40001] INTEGER PRIMARY KEY,[40050])')
        with self.assertRaisesRegex(export.ExportError, '^SCHEMA_UNCONFIRMED$'):
            export.export(db, '1', make_fixture.EXPORTED_AT)

    def test_a_group_with_one_other_speaker_is_not_misrepresented_as_direct(self):
        db = sqlite3.connect(self.db_path)
        self.addCleanup(db.close)
        db.execute('DELETE FROM group_msg_table WHERE [40020]=?', (make_fixture.CAROL,))
        db.commit()
        lines, summary = export.export(db, make_fixture.SELF_UIN, make_fixture.EXPORTED_AT)
        self.assertTrue(all('qq:group:' not in line for line in lines))
        self.assertEqual(summary['excluded_by_reason']['group_shape_unrepresentable'], 2)
        self.assertEqual(summary['emitted'] + sum(summary['excluded_by_reason'].values()), summary['source_rows'])

    def test_a_sender_without_account_identity_is_not_assumed_third_party(self):
        db = sqlite3.connect(self.db_path)
        self.addCleanup(db.close)
        db.execute('UPDATE c2c_msg_table SET [40033]=NULL WHERE [40001]=7001')
        db.commit()
        lines, summary = export.export(db, make_fixture.SELF_UIN, make_fixture.EXPORTED_AT)
        self.assertFalse(any('"id":"7001"' in line for line in lines))
        self.assertEqual(summary['excluded_by_reason']['missing_sender'], 1)
        record = {'kind': 'c2c', 'msg_id': 1, 'peer': 'u_peer', 'sender_uid': b'u_x',
                  'time': make_fixture.T0, 'body_type': 'blob', 'body': make_fixture.text('x'),
                  'body_length': 10}
        for bad in (None, 0, -1, '0', '-1', '', 'not-an-account'):
            with self.subTest(account=bad):
                message, reason, _ = export.map_record({**record, 'sender_uin': bad}, '1')
                self.assertIsNone(message)
                self.assertEqual(reason, 'missing_sender')

    def test_unknown_fields_in_a_text_row_are_reported_as_partial(self):
        db = sqlite3.connect(self.db_path)
        self.addCleanup(db.close)
        db.execute('UPDATE c2c_msg_table SET [40800]=? WHERE [40001]=7001',
                   (make_fixture.text('synthetic') + make_fixture.field(49999, b'opaque'),))
        db.commit()
        _, summary = export.export(db, make_fixture.SELF_UIN, make_fixture.EXPORTED_AT)
        self.assertEqual(summary['emitted_partial']['dropped_unknown_fields'], 2)

    def test_a_media_only_third_speaker_cannot_make_a_group_representable(self):
        db = sqlite3.connect(self.db_path)
        self.addCleanup(db.close)
        db.execute('UPDATE group_msg_table SET [40800]=? WHERE [40020]=?',
                   (make_fixture.image(), make_fixture.CAROL))
        db.commit()
        lines, summary = export.export(db, make_fixture.SELF_UIN, make_fixture.EXPORTED_AT)
        self.assertTrue(all('qq:group:' not in line for line in lines))
        self.assertEqual(summary['excluded_by_reason']['group_shape_unrepresentable'], 2)

    def test_conflicting_sender_scope_is_refused_before_group_inference(self):
        def record(ident, uid, uin):
            body = make_fixture.text('synthetic')
            return {'kind': 'group', 'msg_id': ident, 'peer': 5, 'sender_uid': uid,
                    'sender_uin': uin, 'time': make_fixture.T0, 'body_type': 'blob',
                    'body': body, 'body_length': len(body)}
        records = [record(1, b'u_owner', 1), record(2, b'u_owner', 2), record(3, b'u_other', 3)]
        with self.assertRaisesRegex(export.ExportError, '^SENDER_SCOPE_CONFLICT$'):
            export.convert(records, '1', make_fixture.EXPORTED_AT)

    def test_unknown_fields_inside_text_are_reported_as_partial(self):
        body = make_fixture.segment(1, make_fixture.field(45101, b'synthetic'),
                                    make_fixture.field(49999, b'opaque'))
        record = {'kind': 'c2c', 'msg_id': 1, 'peer': 'u_peer', 'sender_uid': b'u_x',
                  'sender_uin': 2, 'time': make_fixture.T0, 'body_type': 'blob',
                  'body': body, 'body_length': len(body)}
        message, reason, partial = export.map_record(record, '1')
        self.assertIsNotNone(message)
        self.assertIsNone(reason)
        self.assertIn('dropped_unknown_fields', partial)

    def test_failed_second_publication_rolls_back_only_our_first_file(self):
        out = self.dir / 'out.jsonl'
        original = export._publish
        def fail_second(temp, target):
            if target == export.summary_path(out):
                target.write_text('concurrent output', encoding='utf-8')
                raise export.ExportError('OUTPUT_EXISTS')
            return original(temp, target)
        with patch.object(export, '_publish', side_effect=fail_second):
            self.assertEqual(self.run_cli(out), 1)
        self.assertFalse(out.exists())
        self.assertEqual(export.summary_path(out).read_text(encoding='utf-8'), 'concurrent output')
        self.assertEqual(list(self.dir.glob('.qq-export-*')), [])


if __name__ == '__main__':
    unittest.main()
