import sqlite3
import unittest
import quote_candidates


class QuoteCandidateTests(unittest.TestCase):
    def test_scope_time_and_partition_filter_before_candidate_count(self):
        db=sqlite3.connect(':memory:');self.addCleanup(db.close)
        db.execute('CREATE TABLE group_msg_table ([40850],[40027],[40021],[40030],[40050],[40800])')
        db.executemany('INSERT INTO group_msg_table VALUES (?,?,?,?,?,?)',[
            (5,7,'10',10,100,b'BODY NOT READ'),(5,7,'99',99,100,b'OTHER'),
            (5,8,'10',10,100,b'OTHER PART'),(5,7,'10',10,999,b'OUTSIDE')])
        result=quote_candidates.count(db,10,(7,),0,200,[(1,5,b'u','10',7)])
        self.assertEqual(result,{'quote_rows':1,'candidate_hosts':1,'distinct_candidate_targets':1,'ambiguous_hosts':0})
        self.assertNotIn('BODY',str(result))

    def test_same_sequence_is_only_a_candidate_and_can_be_ambiguous(self):
        db=sqlite3.connect(':memory:');self.addCleanup(db.close)
        db.execute('CREATE TABLE group_msg_table ([40850],[40027],[40021],[40030],[40050])')
        db.execute('INSERT INTO group_msg_table VALUES (5,7,\'10\',10,100)')
        result=quote_candidates.count(db,10,(7,),0,200,[(1,5,b'u','10',7),(2,5,b'v','10',7)])
        self.assertEqual(result['ambiguous_hosts'],1)
        self.assertEqual(result['distinct_candidate_targets'],2)


if __name__=='__main__':unittest.main()
