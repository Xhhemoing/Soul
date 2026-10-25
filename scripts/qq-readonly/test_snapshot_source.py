"""Synthetic SQLite coverage/qualification integration; no real QQ input."""
import importlib.util
import io
import json
from pathlib import Path
import sqlite3
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parent))
import snapshot_source as source


def varint(value):
    out = bytearray()
    while value > 127:
        out.append((value & 127) | 128)
        value >>= 7
    return bytes(out + bytes([value]))


def field(number, value):
    wire = 2 if isinstance(value, bytes) else 0
    return varint((number << 3) | wire) + (varint(len(value)) + value if wire else varint(value))


def blob(kind, text=None):
    segment = field(45002, kind)
    if text is not None:
        segment += field(45101, text.encode('utf-8'))
    return field(40800, segment)


class SnapshotSourceTests(unittest.TestCase):
    def fixture(self):
        messages, groups = sqlite3.connect(':memory:'), sqlite3.connect(':memory:')
        self.addCleanup(messages.close)
        self.addCleanup(groups.close)
        messages.execute('CREATE TABLE group_msg_table ([40001] INTEGER PRIMARY KEY,[40003],[40021],[40027],[40030],[40033],[40050],[40850],[40800])')
        groups.execute('CREATE TABLE group_list ([60001],[60007])')
        groups.execute('INSERT INTO group_list VALUES (?,?)', ('10', 'SYNTHETIC_TARGET'))
        for number, content in enumerate((blob(1, '合成文字'), blob(2), b'broken'), 1):
            messages.execute('INSERT INTO group_msg_table VALUES (?,?,?,?,?,?,?,?,?)',
                             (number, number, '10', 7, 10, '2', 1000 + number, 0, content))
        # Out-of-scope rows must never enter coverage or preview.
        messages.execute('INSERT INTO group_msg_table VALUES (?,?,?,?,?,?,?,?,?)',
                         (9, 9, '99', 7, 99, '9', 1001, 0, blob(1, '禁止出现的其他群正文')))
        cfg = {'group_name': 'SYNTHETIC_TARGET', 'self_account_id': '1', 'end_epoch_seconds': 605000}
        header = {'type': 'header', 'format': 'soul-import-v1', 'version': 1, 'exported_at': '2026-10-24T00:00:00Z'}
        return messages, groups, cfg, io.StringIO(json.dumps(header))

    def test_scoped_rows_are_retained_even_when_text_unavailable(self):
        messages, groups, cfg, stream = self.fixture()
        bundle = source.build_bundle(messages, groups, cfg, stream)
        self.assertEqual(bundle['summary']['window_rows'], 3)
        coverage = bundle['message_coverage_summary']
        self.assertEqual(coverage['window_rows'], 3)
        self.assertEqual(coverage['plain_text_rows'], 1)
        self.assertEqual(coverage['non_text_rows'], 1)
        self.assertEqual(coverage['undecoded_rows'], 1)
        self.assertEqual(len(bundle['source_rows_preview']), 3)
        self.assertEqual(bundle['source_rows_preview'][0]['direct_text'], '合成文字')
        self.assertNotIn('禁止出现', json.dumps(bundle, ensure_ascii=False))
        self.assertEqual(bundle['summary']['qualified_candidates'], 0)

    def test_metadata_failure_does_not_produce_false_empty_coverage(self):
        messages, groups, cfg, stream = self.fixture()
        messages.execute('UPDATE group_msg_table SET [40030]=99 WHERE [40001]=1')
        with self.assertRaisesRegex(Exception, '^GROUP_MAPPING_CONFLICT$'):
            source.build_bundle(messages, groups, cfg, stream)

    def test_quote_recovery_remains_explicit(self):
        messages, groups, cfg, stream = self.fixture()
        bundle = source.build_bundle(messages, groups, cfg, stream)
        self.assertNotIn('recovery', bundle)
        stream.seek(0)
        explicit = source.build_bundle(messages, groups, cfg, stream, recover_quotes=True)
        self.assertIn('recovery', explicit)

    def test_preview_uses_text_nodes_and_labels_partial_source(self):
        shell = source.preview_shell()
        self.assertIn('已有历史快照', shell)
        self.assertIn('不计自动合格', shell)
        self.assertNotIn('innerHTML', shell)
        self.assertIn('source_rows_preview', shell)


if __name__ == '__main__':
    unittest.main()
