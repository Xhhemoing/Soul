"""Real SQLCipher/VFS integration with only generated, synthetic sources."""
import json
import os
from pathlib import Path
import tempfile
import time
import unittest

import online_source as source
from test_snapshot_source import blob

KEY = 'SynthKey12345678'


class OnlineCipherTests(unittest.TestCase):
    def fixture(self, *, current_group='10', current_backfill=True):
        temporary = tempfile.TemporaryDirectory(prefix='synthetic-online-', dir=source.ROOT)
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        current, old = root / 'current', root / 'old'
        current.mkdir(); old.mkdir()
        now = int(time.time())
        api = source.legacy.reader.driver()
        for folder in (current, old):
            for name in ('nt_msg.db', 'group_info.db'):
                path = folder / name
                db = api.connect(str(path), isolation_level=None)
                source.legacy.reader.apply_key(db, KEY)
                if name == 'nt_msg.db':
                    db.execute('CREATE TABLE group_msg_table ([40001] INTEGER PRIMARY KEY,[40003],[40020],[40021],[40027],[40030],[40033],[40050],[40850],[40800],[40900])')
                    rows = [(1,1,'uid_2','10',7,10,'2',now-20,0,blob(1,'原有合成文字'),None),
                            (2,2,'uid_1','10',7,10,'1',now-15,0,
                             blob(1,'在线已补入的合成文字') if folder == current and current_backfill else None,None)]
                    if folder == current:
                        rows.append((3,3,'uid_2','10',7,10,'2',now-5,0,blob(1,'快照后新消息'),None))
                    db.executemany('INSERT INTO group_msg_table VALUES (?,?,?,?,?,?,?,?,?,?,?)', rows)
                else:
                    db.execute('CREATE TABLE group_list ([60001],[60007])')
                    db.execute('INSERT INTO group_list VALUES (?,?)',
                               (current_group if folder == current else '10','SYNTHETIC_TARGET'))
                db.close()
                if folder == current:
                    encrypted = path.read_bytes()
                    path.write_bytes(bytes(1024) + encrypted)
        scope = {'group_name':'SYNTHETIC_TARGET','self_account_id':'1',
                 'end_epoch_seconds':now-10,'work_dir':str(old)}
        reader = source.OnlineReader(KEY, scope, current, Path(os.environ['SOULQQ_VFS_DLL']))
        self.addCleanup(reader.close)
        return reader, current, now

    def test_current_source_is_distinct_from_old_snapshot_and_matches_identity(self):
        reader, _, _ = self.fixture()
        result = reader.refresh()
        self.assertEqual(result['source_state'], 'online_committed')
        self.assertEqual(result['summary']['window_rows'], 3)
        self.assertEqual(result['summary']['after_old_snapshot_rows'], 1)
        self.assertEqual(result['historical_null_comparison']['original_null_rows'], 1)
        self.assertEqual(result['historical_null_comparison']['online_primary_backfilled_rows'], 1)
        self.assertEqual(result['historical_null_comparison']['online_still_null_rows'], 0)

    def test_next_transaction_sees_wrapped_wal_commit_without_checkpoint(self):
        reader, directory, now = self.fixture()
        self.assertEqual(reader.refresh()['summary']['window_rows'], 3)
        bootstrap = reader.api.connect(':memory:', isolation_level=None)
        self.addCleanup(bootstrap.close)
        bootstrap.enable_load_extension(True)
        bootstrap.load_extension(os.environ['SOULQQ_VFS_WRITER_DLL'])
        bootstrap.enable_load_extension(False)
        writer = reader.api.connect((directory/'nt_msg.db').as_uri()+'?mode=rw&vfs=soulqq_offset_test_writer',uri=True,isolation_level=None)
        self.addCleanup(writer.close)
        source.legacy.reader.apply_key(writer, KEY)
        writer.execute('PRAGMA journal_mode=WAL')
        writer.execute('PRAGMA wal_autocheckpoint=0')
        writer.execute('INSERT INTO group_msg_table VALUES (4,4,?,?,?,?,?,?,?,?,?)',
                       ('uid_2','10',7,10,'2',now,0,blob(1,'WAL新提交文字'),None))
        result = reader.refresh()
        self.assertEqual(result['summary']['window_rows'], 4)
        self.assertEqual(result['summary']['after_old_snapshot_rows'], 2)
        self.assertEqual(result['source_rows_preview'][-1]['direct_text'], 'WAL新提交文字')

    def test_reused_group_name_cannot_switch_the_approved_group_id(self):
        reader, _, _ = self.fixture(current_group='99')
        with self.assertRaisesRegex(source.OnlineError, '^GROUP_MAPPING_CONFLICT$'):
            reader.refresh()

    def test_real_sqlcipher_ordinary_fts_recovers_only_a_labeled_projection(self):
        reader,directory,now=self.fixture(current_backfill=False)
        path=directory/'group_msg_fts.db'
        db=reader.api.connect(str(path),isolation_level=None)
        source.legacy.reader.apply_key(db,KEY)
        db.execute('CREATE TABLE group_msg_fts ([40001] INTEGER UNIQUE,[40003] INTEGER,[40010] INTEGER,[40020] TEXT,[40021] TEXT,[40027] INTEGER,[40050] INTEGER,[41701] TEXT)')
        db.execute('INSERT INTO group_msg_fts VALUES (2,2,2,?,?,?,?,?)',('uid_1','10',7,now-15,'搜索投影的合成文字'))
        db.close()
        path.write_bytes(bytes(1024)+path.read_bytes())
        bundle=reader.refresh()
        self.assertEqual(bundle['summary']['primary_body_missing_rows'],1)
        self.assertEqual(bundle['historical_null_comparison']['online_still_null_rows'],1)
        self.assertEqual(bundle['fts_source']['state'],'available')
        self.assertEqual(bundle['fts_source']['original_total_rows'],1)
        self.assertEqual(bundle['fts_source']['original_counts']['matched_text_projection_rows'],1)
        self.assertEqual(bundle['source_rows_preview'][1]['fts_text'],'搜索投影的合成文字')
        self.assertIsNone(bundle['source_rows_preview'][1]['direct_text'])
        self.assertEqual(bundle['qualification_state'],'not_run')


if __name__ == '__main__':
    unittest.main()
