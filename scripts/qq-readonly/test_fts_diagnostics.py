import sqlite3
import unittest
import fts_diagnostics as diagnostic
from test_fts_projection import database,insert,EXPECTED


class FtsDiagnosticTests(unittest.TestCase):
    def test_metadata_presence_separates_absence_and_identity_conflict(self):
        db=database();self.addCleanup(db.close)
        insert(db)
        other=dict(EXPECTED,id=102,partition=404)
        insert(db,other)
        targets={101:dict(EXPECTED),102:dict(EXPECTED,id=102),103:dict(EXPECTED,id=103)}
        counts=diagnostic.metadata_presence(db,targets)
        self.assertEqual(counts['target_rows'],3)
        self.assertEqual(counts['found_target_rows'],2)
        self.assertEqual(counts['not_found_target_rows'],1)
        self.assertEqual(counts['fully_matching_metadata_rows'],1)
        self.assertEqual(counts['partition_value_mismatch_rows'],1)

    def test_presence_probe_never_selects_text_or_filename(self):
        db=database();self.addCleanup(db.close);insert(db)
        calls=[]
        class Connection:
            def execute(self,sql,args=()):
                calls.append(sql)
                return db.execute(sql,args)
        diagnostic.metadata_presence(Connection(),{101:dict(EXPECTED)})
        self.assertFalse(any('41701' in query or '41702' in query or ' MATCH ' in query for query in calls))


if __name__=='__main__':unittest.main()
