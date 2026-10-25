"""Shared-hook integration: generated SQLCipher data and static R4 HTTP."""
import json
import os
import sys
import unittest

import online_source as source
import r4_online_source as r4
import test_online_cipher as cipher
from test_snapshot_source import blob, field

sys.path.insert(0, str(source.ROOT / 'tools/s1-replay-intake'))
from test_candidate_preview import RunningPreview


class R4CipherTests(unittest.TestCase):
    def test_bound_quote_metadata_traverses_sqlcipher_without_using_target_row_id(self):
        reader, directory, now = cipher.OnlineCipherTests.fixture(self)
        bootstrap = reader.api.connect(':memory:', isolation_level=None)
        self.addCleanup(bootstrap.close)
        bootstrap.enable_load_extension(True)
        bootstrap.load_extension(os.environ['SOULQQ_VFS_WRITER_DLL'])
        bootstrap.enable_load_extension(False)
        writer = reader.api.connect((directory / 'nt_msg.db').as_uri() + '?mode=rw&vfs=soulqq_offset_test_writer',
                                    uri=True, isolation_level=None)
        self.addCleanup(writer.close)
        source.legacy.reader.apply_key(writer, cipher.KEY)
        writer.execute('ALTER TABLE group_msg_table ADD COLUMN [40006]')
        writer.execute('UPDATE group_msg_table SET [40006]=-9 WHERE [40001]=1')
        snapshot = field(45101, b'QUOTED_CACHE_SENTINEL')
        quote = field(40800, field(45002, 7) + field(47402, 1) + field(47404, now-20) +
                      field(40020, b'uid_2') + field(47416, 2**64-9) + field(47418, 0) +
                      field(47423, snapshot) + field(47423, snapshot))
        quote += field(40800, field(45002, 1) + field(45101, '合成绑定回复'.encode()) + field(45103, 0))
        writer.execute('UPDATE group_msg_table SET [40850]=1,[40800]=? WHERE [40001]=2', (quote,))
        result = r4.prepare(reader, recover_quotes=True)
        self.assertEqual(result['recovery']['recovered'], 1)
        self.assertEqual(result['summary']['qualified_candidates'], 1)
        self.assertEqual(result['candidates'][0]['reference']['text'], '合成绑定回复')
        self.assertNotIn('QUOTED_CACHE_SENTINEL', str(result))
        self.assertIsNone(reader._key)

    def test_single_online_prepare_closes_reader_and_http_keeps_same_material(self):
        reader, directory, _ = cipher.OnlineCipherTests.fixture(self)
        bootstrap = reader.api.connect(':memory:', isolation_level=None)
        self.addCleanup(bootstrap.close)
        bootstrap.enable_load_extension(True)
        bootstrap.load_extension(os.environ['SOULQQ_VFS_WRITER_DLL'])
        bootstrap.enable_load_extension(False)
        writer = reader.api.connect((directory / 'nt_msg.db').as_uri() + '?mode=rw&vfs=soulqq_offset_test_writer',
                                    uri=True, isolation_level=None)
        self.addCleanup(writer.close)
        source.legacy.reader.apply_key(writer, cipher.KEY)
        writer.execute('UPDATE group_msg_table SET [40850]=1 WHERE [40001]=2')

        bundle = r4.prepare(reader, recover_quotes=True)
        self.assertIsNone(reader._key)
        self.assertEqual(bundle['source_state'], 'online_committed')
        self.assertEqual(bundle['qualification_state'], 'completed')
        self.assertEqual(bundle['summary']['structure_candidates'], 1)
        self.assertEqual(bundle['summary']['qualified_candidates'], 1)
        self.assertEqual(bundle['acquisition_summary']['window_rows'], 3)
        self.assertNotIn('source_rows_preview', bundle)
        self.assertEqual(bundle['candidates'][0]['reference']['text'], '在线已补入的合成文字')

        preview = RunningPreview(bundle)
        try:
            def get():
                code, _, payload = preview.request('/data', headers={'Origin': preview.origin})
                self.assertEqual(code, 200)
                return json.loads(payload)
            first = get()
            writer.execute('UPDATE group_msg_table SET [40800]=? WHERE [40001]=2', (blob(1, '后来写入的合成变化'),))
            second = get()
            self.assertEqual(first['bundle'], second['bundle'])
            self.assertLessEqual(second['remaining_ms'], first['remaining_ms'])
            self.assertNotIn('在线已补入的合成文字', '\n'.join(preview.sink.saved))
        finally:
            preview.close()
        self.assertFalse(preview.thread.is_alive())
        self.assertEqual(bundle, {})
        self.assertEqual(preview.sink.lines.get(timeout=1), {'status': 'CLOSED', 'reason': 'user_closed'})


if __name__ == '__main__':
    unittest.main()
