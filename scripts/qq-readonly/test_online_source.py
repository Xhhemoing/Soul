"""In-memory, synthetic online-query behavior; no QQ source access."""
import io
import json
import sqlite3
import unittest
from unittest.mock import patch
from test_snapshot_source import blob
import online_source as source


class OnlineSourceTests(unittest.TestCase):
    def fixture(self):
        db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(db.close)
        db.execute('CREATE TABLE group_msg_table ([40001] INTEGER PRIMARY KEY,[40003],[40020],[40021],[40027],[40030],[40033],[40050],[40850],[40800],[40900])')
        self.add(db, 1, 1000, blob(1, '第一条合成文字'))
        self.add(db, 2, 1100, None)
        self.add(db, 3, 1200, blob(2))
        self.add(db, 9, 1200, blob(1, '其他群不得出现'), group='99')
        return db

    @staticmethod
    def add(db, ident, timestamp, body, *, group='10'):
        db.execute('INSERT INTO group_msg_table VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                   (ident, ident, 'u_2', group, 7, int(group), '2', timestamp, 0, body, None))

    def test_current_query_includes_new_commits_and_separates_sql_null(self):
        db = self.fixture()
        first = source.read_window(db, '10', '1', end=605000, old_end=1050)
        self.assertEqual(first['summary']['window_rows'], 3)
        self.assertEqual(first['summary']['primary_body_missing_rows'], 1)
        self.assertEqual(first['summary']['undecoded_blob_rows'], 0)
        self.assertEqual(first['summary']['after_old_snapshot_rows'], 2)
        self.assertEqual(first['source_rows_preview'][1]['status'], 'primary_body_missing')
        self.assertNotIn('其他群不得出现', json.dumps(first, ensure_ascii=False))
        self.add(db, 4, 1300, blob(1, '新提交文字'))
        second = source.read_window(db, '10', '1', end=605000, old_end=1050)
        self.assertEqual(second['summary']['window_rows'], 4)
        self.assertEqual(second['source_rows_preview'][-1]['direct_text'], '新提交文字')

    def test_source_mapping_conflict_is_not_silently_accepted(self):
        db = self.fixture()
        db.execute('UPDATE group_msg_table SET [40030]=99 WHERE [40001]=1')
        with self.assertRaisesRegex(Exception, '^GROUP_MAPPING_CONFLICT$'):
            source.read_window(db, '10', '1', end=605000, old_end=1050)

    def test_online_summary_has_no_fabricated_qualification(self):
        bundle = source.read_window(self.fixture(), '10', '1', end=605000, old_end=1050)
        summary = source.safe_summary(bundle)
        self.assertEqual(summary['kind'], 'online_acquisition')
        self.assertNotIn('qualified_candidates', summary)
        self.assertEqual(bundle['qualification_state'], 'not_run')
        bundle['summary']['secret'] = 'synthetic-secret'
        with self.assertRaisesRegex(Exception, '^PREVIEW_INPUT_INVALID$'):
            source.safe_summary(bundle)

    def test_oversize_blob_retains_storage_cause_without_fetching_body(self):
        db = self.fixture()
        db.execute('UPDATE group_msg_table SET [40800]=? WHERE [40001]=2', (bytes(65537),))
        bundle = source.read_window(db, '10', '1', end=605000, old_end=1050)
        self.assertEqual(bundle['storage_diagnostics']['blob_over_limit_rows'], 1)
        self.assertEqual(bundle['source_rows_preview'][1]['storage_reason'], 'blob_over_limit')
        self.assertIsNone(bundle['source_rows_preview'][1]['direct_text'])

    def test_absent_uid_does_not_become_a_complete_identity_match(self):
        db = self.fixture()
        db.execute('UPDATE group_msg_table SET [40020]=NULL WHERE [40001]=2')
        old_row = source._select_rows(db, '10', 0, 2000, identities=[2])[0]
        old_expected = source._identity(old_row)
        db.execute('UPDATE group_msg_table SET [40800]=? WHERE [40001]=2', (blob(1,'后来出现的合成文字'),))
        bundle = source.read_window(db, '10', '1', end=605000, old_end=1050,
                                    historical_nulls={2:old_expected})
        self.assertEqual(bundle['historical_null_comparison']['online_primary_backfilled_rows'],0)
        self.assertEqual(bundle['historical_null_comparison']['identity_conflict_rows'],1)

    def test_payload_budget_stops_cursor_before_materializing_all_rows(self):
        class CountingRows:
            consumed = 0
            def __iter__(self):
                for ident in range(1000):
                    self.consumed += 1
                    yield (ident,ident,b'uid','10',7,10,'2',1000,0,'blob',bytes(65536),65536,bytes(65536))
            def fetchall(self):
                return list(self)
        cursor = CountingRows()
        class FakeDb:
            def execute(self, sql, params=None):
                if sql.startswith('PRAGMA'):
                    return [(0,str(n)) for n in (40001,40003,40020,40021,40027,40030,40033,40050,40850,40800,40900)]
                return cursor
        with self.assertRaisesRegex(Exception,'^TEXT_LIMIT$'):
            source._select_rows(FakeDb(),'10',0,2000)
        self.assertLessEqual(cursor.consumed,129)

    def test_indexed_partition_is_never_an_authorization_substitute(self):
        db = self.fixture()
        db.execute('CREATE INDEX synthetic_partition ON group_msg_table ([40027],[40003])')
        bundle=source.read_window(db,'10','1',end=605000,old_end=1050,partitions=(7,))
        self.assertEqual(bundle['summary']['window_rows'],3)
        self.assertNotIn('其他群不得出现',json.dumps(bundle,ensure_ascii=False))

    def test_same_identity_cache_in_another_reply_can_be_a_separate_candidate(self):
        import test_cached_body as cache_fixture
        db=self.fixture()
        identity={'id':2,'seq':2,'peer':'10','group':10,'author':2,'time':1100,'sender_uid':'u_2'}
        cache=cache_fixture.body(cache_fixture.content(identity,(cache_fixture.text('合成同身份缓存'.encode()),)))
        db.execute('UPDATE group_msg_table SET [40850]=2,[40900]=? WHERE [40001]=3',(cache,))
        bundle=source.read_window(db,'10','1',end=605000,old_end=1050)
        self.assertEqual(bundle['summary']['cached_candidate_rows'],1)
        self.assertEqual(bundle['source_rows_preview'][1]['cached_text'],'合成同身份缓存')
        self.assertIsNone(bundle['source_rows_preview'][1]['direct_text'])
        self.assertEqual(bundle['source_rows_preview'][1]['status'],'primary_body_missing')

    def test_bound_fts_projection_is_separate_from_missing_primary_body(self):
        db=self.fixture()
        fts=sqlite3.connect(':memory:')
        self.addCleanup(fts.close)
        fts.execute('CREATE TABLE group_msg_fts ([40001] INTEGER UNIQUE,[40003] INTEGER,[40010] INTEGER,[40020] TEXT,[40021] TEXT,[40027] INTEGER,[40050] INTEGER,[41701] TEXT)')
        fts.execute('INSERT INTO group_msg_fts VALUES (2,2,2,?,?,?,?,?)',('u_2','10',7,1100,'合成搜索投影'))
        bundle=source.read_window(db,'10','1',end=605000,old_end=1050,fts_db=fts)
        self.assertEqual(bundle['fts_source']['state'],'available')
        self.assertEqual(bundle['fts_source']['window_projection_rows'],1)
        self.assertEqual(bundle['source_rows_preview'][1]['fts_text'],'合成搜索投影')
        self.assertIsNone(bundle['source_rows_preview'][1]['direct_text'])
        self.assertEqual(bundle['source_rows_preview'][1]['status'],'primary_body_missing')
        self.assertEqual(bundle['summary']['primary_body_missing_rows'],1)
        self.assertEqual(bundle['qualification_state'],'not_run')

    def test_fts_eligible_subset_does_not_replace_original_missing_denominator(self):
        db=self.fixture()
        old=source._identity(source._select_rows(db,'10',0,2000,identities=[2])[0])
        db.execute('UPDATE group_msg_table SET [40800]=? WHERE [40001]=2',(blob(1,'主正文已经补入'),))
        fts=sqlite3.connect(':memory:')
        self.addCleanup(fts.close)
        bundle=source.read_window(db,'10','1',end=605000,old_end=1050,fts_db=fts,historical_nulls={2:old})
        self.assertEqual(bundle['historical_null_comparison']['online_primary_backfilled_rows'],1)
        self.assertEqual(bundle['fts_source']['original_total_rows'],1)
        self.assertEqual(bundle['fts_source']['original_eligible_rows'],0)
        self.assertEqual(bundle['fts_source']['state'],'not_needed')
        self.assertEqual(bundle['fts_source']['original_counts']['window_rows'],0)

    def test_each_window_payload_is_decoded_only_once(self):
        db=self.fixture()
        with patch.object(source,'_storage',wraps=source._storage) as decode:
            result=source.read_window(db,'10','1',end=605000,old_end=1050)
        self.assertEqual(decode.call_count,result['summary']['window_rows'])


if __name__ == '__main__':
    unittest.main()
