"""Synthetic metadata-only diagnostics, including confounding status values."""
import sqlite3
import unittest

try:
    import missing_metadata as subject
except ModuleNotFoundError:
    subject = None


class MissingMetadataTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(subject, 'missing metadata implementation absent')
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.execute('CREATE TABLE group_msg_table ([40001] INTEGER PRIMARY KEY,[40003],[40020],[40021],[40027],[40030],[40033],[40050],[40011],[40012],[40013],[40041],[40800],[40801],[40900])')
        self.db.execute('CREATE INDEX local_partition ON group_msg_table ([40027])')
        # Same status/type can have NULL or body; it must never prove a cause.
        self.db.executemany('INSERT INTO group_msg_table VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', [
            (1,11,'u1','10',7,10,1,999990,2,1,0,2,None,b'PRIVATE EXTRA',None),
            (2,12,'u2','10',7,10,2,999991,2,1,0,2,b'PRIVATE BODY',None,b'PRIVATE CACHE'),
            (3,13,'u3','99',7,99,3,999992,5,4,0,2,b'OTHER GROUP',None,None)])
        self.historical = {1:dict(id=1,seq=11,sender_uid='u1',peer='10',group=10,author=1,time=999990)}

    def test_preserves_missing_denominator_and_confounded_flags(self):
        result=subject.diagnose(self.db,10,'1',1000000,self.historical)
        self.assertEqual(result['comparison']['original_rows'],1)
        self.assertEqual(result['comparison']['same_identity_still_null_rows'],1)
        self.assertEqual(result['missing']['rows'],1)
        self.assertEqual(result['controls']['rows'],1)
        self.assertEqual(result['missing']['flags'],result['controls']['flags'])
        self.assertEqual(result['missing']['payloads']['40801']['blob_rows'],1)
        self.assertNotIn('PRIVATE',str(result))
        self.assertNotIn('OTHER GROUP',str(result))
        self.assertEqual(result['cause'],'not_inferred')

    def test_no_payload_or_unbounded_identity_value_selected(self):
        outer=self
        class Spy:
            def execute(self,sql,parameters=()):
                if sql.startswith('SELECT') and 'FROM group_msg_table' in sql:
                    outer.assertNotRegex(sql,r'(?i)(?:,|SELECT)\s*\[40800\]\s*(?:,|FROM)')
                    outer.assertNotRegex(sql,r'(?i)(?:,|SELECT)\s*\[40801\]\s*(?:,|FROM)')
                    outer.assertNotRegex(sql,r'(?i)(?:,|SELECT)\s*\[40900\]\s*(?:,|FROM)')
                    outer.assertIn('[40021] IN (?,?)',sql)
                return outer.db.execute(sql,parameters)
        subject.diagnose(Spy(),10,'1',1000000,self.historical)

    def test_changed_identity_not_used_as_original_missing(self):
        self.db.execute('UPDATE group_msg_table SET [40020]=? WHERE [40001]=1',('different',))
        result=subject.diagnose(self.db,10,'1',1000000,self.historical)
        self.assertEqual(result['comparison']['identity_conflict_rows'],1)
        self.assertEqual(result['missing']['rows'],0)

    def test_unique_payload_sibling_is_evidence_not_original_id_backfill(self):
        self.db.execute('UPDATE group_msg_table SET [40003]=11,[40020]=?,[40033]=1,[40050]=999990 WHERE [40001]=2',('u1',))
        result=subject.diagnose(self.db,10,'1',1000000,self.historical)
        self.assertEqual(result['linkage']['unique_full_metadata_sibling_rows'],1)
        self.assertEqual(result['linkage']['distinct_sibling_rows'],1)
        self.assertEqual(result['linkage']['sequence_candidate_rows'],1)
        self.assertNotIn('sequence_only_candidate_rows',result['linkage'])
        self.assertEqual(result['comparison']['same_identity_still_null_rows'],1)
        self.assertEqual(result['cause'],'not_inferred')

    def test_similar_sequence_with_different_author_or_time_is_not_exact(self):
        self.db.execute('UPDATE group_msg_table SET [40003]=11 WHERE [40001]=2')
        result=subject.diagnose(self.db,10,'1',1000000,self.historical)
        self.assertEqual(result['linkage']['unique_full_metadata_sibling_rows'],0)

    def test_unexpected_enum_storage_never_enters_python_as_payload(self):
        self.db.execute('UPDATE group_msg_table SET [40011]=? WHERE [40001]=1',(b'PRIVATE_ENUM_VALUE',))
        row=subject._select(self.db,subject._columns(self.db),10,ids=[1])[0]
        self.assertEqual(row[8],-1)
        result=subject.diagnose(self.db,10,'1',1000000,self.historical)
        self.assertEqual(result['missing']['flags'],{'unclassified':1})

    def test_recent_preview_source_checks_only_ids_not_preview_bytes(self):
        self.db.execute('CREATE TABLE recent_contact_v3_table ([40001],[40003],[40010],[40021],[40050],[40051])')
        self.db.execute('INSERT INTO recent_contact_v3_table VALUES (9,9,2,?,1000001,?)',('10',b'PRIVATE PREVIEW'))
        result=subject.local_sources(self.db,10,self.historical)
        self.assertEqual(result['recent_original_id_matches'],0)
        self.assertEqual(result['recent_nonempty_projection_rows'],1)
        self.assertEqual(result['candidate_group_body_tables'],1)
        self.assertNotIn('PRIVATE',str(result))

    def test_recent_source_filters_other_group_and_private_chat(self):
        self.db.execute('CREATE TABLE recent_contact_v3_table ([40001],[40003],[40010],[40021],[40050],[40051])')
        self.db.executemany('INSERT INTO recent_contact_v3_table VALUES (1,11,?,?,999990,?)',
                            [(2,'99',b'OTHER GROUP'),(1,'10',b'PRIVATE CHAT')])
        result=subject.local_sources(self.db,10,self.historical)
        self.assertEqual(result['recent_rows'],0)
        self.assertEqual(result['recent_original_id_matches'],0)

    def test_multiple_recent_rows_do_not_produce_false_no_intersection(self):
        self.db.execute('CREATE TABLE recent_contact_v3_table ([40001],[40003],[40010],[40021],[40050],[40051])')
        self.db.executemany('INSERT INTO recent_contact_v3_table VALUES (?,11,2,?,999990,?)',
                            [(i,'10',b'PRIVATE PREVIEW') for i in (9,10,11,1)])
        result=subject.local_sources(self.db,10,self.historical)
        self.assertIsNone(result['recent_original_id_matches'])
        self.assertEqual(result['recent_state'],'ambiguous')


if __name__=='__main__':unittest.main()
