"""Equivalent full-set historical NULL predicates, including SQL NULLs."""
import sqlite3
import unittest

try:
    import historical_query as subject
except ModuleNotFoundError:
    subject=None


class HistoricalQueryTests(unittest.TestCase):
    def test_short_circuit_forms_preserve_all_partitions_and_null_semantics(self):
        self.assertIsNotNone(subject,'historical query implementation absent')
        db=sqlite3.connect(':memory:');self.addCleanup(db.close)
        db.execute('CREATE TABLE group_msg_table ([40001] INTEGER PRIMARY KEY,[40003],[40020],[40021],[40027],[40030],[40033],[40050],[40800])')
        rows=[(1,1,'u','10',7,10,2,999999,None),(2,2,'v','10',8,10,3,999998,None),
              (3,3,'w','99',7,99,4,999999,None),(4,4,'u','10',7,10,2,None,None),
              (5,5,'u',None,7,10,2,999999,None),(6,6,'u','10',7,10,2,999999,b'BODY'),
              (7,7,'u','10',None,10,2,395200,None)]
        db.executemany('INSERT INTO group_msg_table VALUES (?,?,?,?,?,?,?,?,?)',rows)
        expected=subject.read(db,'10',1000000,'legacy')
        self.assertEqual(set(expected),{1,2,7})
        self.assertEqual(subject.preferred_strategy(db),'time_group_first')
        for strategy in ('null_first','time_first','time_group_first'):
            self.assertEqual(subject.read(db,'10',1000000,strategy),expected)
        db.execute('CREATE INDEX useful_group_time ON group_msg_table ([40021],[40050])')
        self.assertEqual(subject.preferred_strategy(db),'legacy')

    def test_comparison_uses_explicit_transactions_with_actual_sqlcipher_driver(self):
        from test_online_cipher import OnlineCipherTests
        helper=OnlineCipherTests('test_current_source_is_distinct_from_old_snapshot_and_matches_identity')
        self.addCleanup(helper.doCleanups)
        owned,_,_=helper.fixture(current_backfill=False)
        owned.refresh()
        trials=subject.compare(owned)
        self.assertEqual(len(trials),2)
        self.assertTrue(all(t['status']=='OK' and t['missing']==t['extra']==t['conflicts']==0 for t in trials))

    def test_unknown_index_metadata_keeps_legacy_strategy(self):
        class OldMetadata:
            def execute(self,sql):return [(0,'synthetic',0)]
        self.assertEqual(subject.preferred_strategy(OldMetadata()),'legacy')


if __name__=='__main__':unittest.main()
