"""Synthetic quote projection integration; no real source or file IO."""
import json
import sqlite3
import unittest
from unittest.mock import patch

import online_source as source
from test_quote_probe import EXPECTED, database, field, host, quote


def quoted(text=b'QUOTED PROJECTION'):
    return quote(values={47416:901,40021:None},
                 extra=field(47423,field(45002,1)+field(45101,text)))


class OnlineQuoteTests(unittest.TestCase):
    def fixture(self, *, reference=True):
        db=database(reference)
        self.addCleanup(db.close)
        host(db,body=quoted())
        return db

    def read(self,db,**options):
        result=source.read_window(db,'10','1',end=604800,old_end=200,**options)
        self.assertIn('quote_projection',result)
        self.assertIn('historical_quote_previews',result)
        for row in result['source_rows_preview']:
            self.assertIn('quoted_text',row)
            self.assertIn('quote_reason',row)
        return result

    def test_quote_is_separate_from_missing_primary_and_existing_summary(self):
        db=self.fixture()
        rows=source._select_rows(db,'10',0,200)
        self.assertTrue(all(len(row)==14 for row in rows))
        result=self.read(db)
        target=next(row for row in result['source_rows_preview'] if row['status']=='primary_body_missing')
        self.assertEqual(target['quoted_text'],'QUOTED PROJECTION')
        self.assertEqual(target['quote_reason'],'matched_quote_projection')
        self.assertIsNone(target['direct_text'])
        self.assertEqual(result['summary']['primary_body_missing_rows'],1)
        self.assertEqual(set(result['summary']),{'kind',*source.SUMMARY_COUNTS})
        self.assertEqual(result['qualification_state'],'not_run')
        self.assertEqual(result['quote_projection']['matched_rows'],1)
        self.assertEqual(result['historical_quote_previews'],[])
        source.safe_summary(result)

    def test_absent_or_noninteger_40006_does_not_fall_back_to_target_id(self):
        for reference in (False,True):
            db=self.fixture(reference=reference)
            if reference:
                db.execute('UPDATE group_msg_table SET [40006]=\'901\' WHERE [40001]=101')
            result=self.read(db)
            target=result['source_rows_preview'][0]
            self.assertIsNone(target['quoted_text'])
            self.assertEqual(target['quote_reason'],'unavailable')
            self.assertEqual(result['quote_projection']['matched_rows'],0)

    def test_same_sequence_outside_window_blocks_projection(self):
        db=self.fixture()
        db.execute('INSERT INTO group_msg_table ([40001],[40003],[40020],[40021],[40027],[40030],[40033],[40050],[40850]) VALUES (999,5,\'other\',\'10\',7,10,30,999999,0)')
        result=self.read(db)
        self.assertEqual(result['quote_projection']['matched_rows'],0)
        self.assertEqual(result['quote_projection']['ambiguous_rows'],1)
        self.assertIsNone(result['source_rows_preview'][0]['quoted_text'])

    def test_multiple_hosts_or_multiple_current_targets_are_rejected(self):
        for extra_host in (True,False):
            db=self.fixture()
            if extra_host:
                host(db,103,body=quoted())
            else:
                db.execute('INSERT INTO group_msg_table ([40001],[40003],[40020],[40021],[40027],[40030],[40033],[40050],[40850]) VALUES (103,5,\'other\',\'10\',7,10,20,101,0)')
            result=self.read(db)
            self.assertEqual(result['quote_projection']['matched_rows'],0)
            self.assertGreater(result['quote_projection']['ambiguous_rows'],0)
            self.assertTrue(all(row['quoted_text'] is None for row in result['source_rows_preview']))

    def test_other_group_or_typed_partition_host_is_not_a_candidate(self):
        for group,partition in (('99',7),('10','7')):
            db=database(True);self.addCleanup(db.close)
            host(db,partition=partition,group=group,body=quoted())
            result=self.read(db)
            self.assertEqual(result['quote_projection']['candidate_rows'],0)
            self.assertEqual(result['quote_projection']['matched_rows'],0)

    def test_missing_source_identity_cannot_use_quote_metadata_to_fill_it(self):
        db=self.fixture()
        db.execute('UPDATE group_msg_table SET [40020]=NULL WHERE [40001]=101')
        result=self.read(db)
        self.assertEqual(result['quote_projection']['matched_rows'],0)
        self.assertIsNone(result['source_rows_preview'][0]['quoted_text'])

    def test_outside_window_original_target_has_anonymous_owned_preview(self):
        db=self.fixture()
        db.execute('UPDATE group_msg_table SET [40050]=300 WHERE [40001]=102')
        result=source.read_window(db,'10','1',end=605000,old_end=200,historical_nulls={101:EXPECTED})
        self.assertIn('historical_quote_previews',result)
        previews=result['historical_quote_previews']
        self.assertEqual(previews,[{'row':1,'quoted_text':'QUOTED PROJECTION','quote_reason':'matched_quote_projection'}])
        self.assertEqual(result['quote_projection']['historical_rows'],1)
        self.assertEqual(result['historical_null_comparison']['online_still_null_rows'],1)
        self.assertEqual(result['historical_null_comparison']['online_primary_backfilled_rows'],0)
        self.assertEqual(result['summary']['window_rows'],1)
        source.legacy.preview._clear(result)
        self.assertEqual(previews,[])

    def test_candidate_cap_limits_only_quote_batch_without_extra_queries(self):
        db=database(True);self.addCleanup(db.close)
        db.execute('DELETE FROM group_msg_table')
        for seq in range(1,34):
            db.execute('INSERT INTO group_msg_table ([40001],[40003],[40020],[40021],[40027],[40030],[40033],[40050],[40850]) VALUES (?,?,\'u_author\',\'10\',7,10,20,100,0)',(seq,seq))
            db.execute('INSERT INTO group_msg_table ([40001],[40003],[40020],[40021],[40027],[40030],[40033],[40050],[40850],[40800]) VALUES (?,?,\'u_host\',\'10\',7,10,30,150,?,?)',(1000+seq,1000+seq,seq,quoted()))
        queries=[];db.set_trace_callback(queries.append)
        result=self.read(db)
        self.assertEqual(result['quote_projection']['state'],'limited')
        self.assertEqual(result['quote_projection']['matched_rows'],0)
        self.assertEqual(result['summary']['primary_body_missing_rows'],33)
        self.assertFalse(any('LIMIT 2' in sql for sql in queries))

    def test_only_referenced_targets_receive_bounded_uniqueness_queries(self):
        db=self.fixture()
        for number in range(200,230):
            db.execute('INSERT INTO group_msg_table ([40001],[40003],[40020],[40021],[40027],[40030],[40033],[40050],[40850]) VALUES (?,?,\'u_author\',\'10\',7,10,20,100,0)',(number,number))
        db.commit()
        queries=[];db.set_trace_callback(queries.append)
        result=self.read(db)
        bounded=[sql for sql in queries if 'LIMIT 2' in sql]
        self.assertEqual(len(bounded),2)
        self.assertTrue(all('[40021] IN' in sql and 'typeof([40027])' in sql for sql in bounded))
        self.assertEqual(queries[0],'BEGIN')
        self.assertEqual(queries[-1],'ROLLBACK')
        self.assertEqual(result['quote_projection']['candidate_rows'],1)


if __name__=='__main__':
    unittest.main()
