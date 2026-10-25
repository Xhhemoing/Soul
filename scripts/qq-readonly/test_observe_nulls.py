import unittest
import contextlib
from types import SimpleNamespace
from unittest.mock import patch
import observe_nulls as subject
from observe_nulls import transitions


class ObservationTests(unittest.TestCase):
    def counters(self):
        return dict.fromkeys(('newly_observed_rows','newly_observed_null_rows','newly_observed_blob_rows',
            'newly_observed_type1_null_rows','null_to_blob_events','blob_to_null_events','type_change_events','not_returned_in_next_poll_events'),0)

    def test_newly_observed_null_is_not_reported_as_blob_deletion(self):
        counts=self.counters()
        transitions({1:(1,'blob',2)},{1:(1,'blob',2),2:(2,'null',1)},counts)
        self.assertEqual(counts['newly_observed_null_rows'],1)
        self.assertEqual(counts['blob_to_null_events'],0)

    def test_value_transition_and_disappearance_have_distinct_counts(self):
        counts=self.counters()
        transitions({1:(1,'blob',2),2:(2,'null',1),3:(3,'blob',2)},
                    {1:(1,'null',1),2:(2,'blob',2)},counts)
        self.assertEqual(counts['null_to_blob_events'],1)
        self.assertEqual(counts['blob_to_null_events'],1)
        self.assertEqual(counts['not_returned_in_next_poll_events'],1)

    def fixture(self,wrong_group=False):
        class Cursor(list):
            def fetchone(self):return self[0]
        class Db:
            polls=0
            def execute(inner,sql,parameters=()):
                if 'max([40003])' in sql:return Cursor([(500,)])
                if sql.startswith('SELECT [40001]'):
                    inner.polls+=1
                    return Cursor([(1,'null',1,99 if wrong_group else 10)])
                return Cursor()
        db=Db()
        @contextlib.contextmanager
        def connect(name):yield db
        return SimpleNamespace(approved_group=10,historical_nulls={1:{}},scope={},connect=connect),db

    def test_deadline_prevents_new_poll_after_sleep(self):
        owned,db=self.fixture();clock={'now':0.0}
        def sleep(_):clock['now']+=100
        with patch.object(subject.missing_metadata,'_columns',return_value=set()), \
             patch.object(subject.missing_metadata,'_select',return_value=[(1,1,b'u','10',7)]), \
             patch.object(subject.source.legacy.qualification.metadata,'resolve_group',return_value=10), \
             patch.object(subject.time,'monotonic',side_effect=lambda:clock['now']), \
             patch.object(subject.time,'sleep',side_effect=sleep):
            result=subject.run(owned)
        self.assertEqual(result['samples'],1)
        self.assertEqual(db.polls,1)
        self.assertEqual(result['duration_overrun_ms'],40000)

    def test_reverse_group_conflict_is_rejected(self):
        owned,_=self.fixture(wrong_group=True)
        with patch.object(subject.missing_metadata,'_columns',return_value=set()), \
             patch.object(subject.missing_metadata,'_select',return_value=[(1,1,b'u','10',7)]), \
             patch.object(subject.source.legacy.qualification.metadata,'resolve_group',return_value=10):
            with self.assertRaisesRegex(Exception,'^GROUP_MAPPING_CONFLICT$'):
                subject.run(owned)


if __name__=='__main__':unittest.main()
