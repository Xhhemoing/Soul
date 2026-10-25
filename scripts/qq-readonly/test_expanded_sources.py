"""Only synthetic in-memory SQLite and hand-built wire fixtures."""
import importlib.util
import contextlib
import json
import unittest
from unittest.mock import patch
from test_quote_probe import EXPECTED, database, field, host, quote

expanded = None if importlib.util.find_spec('expanded_sources') is None else __import__('expanded_sources')


def quoted():
    return quote(values={47416: 901, 40021: None}, extra=field(47423,
                 field(45002, 1) + field(45101, b'PRIVATE')))


def content(**overrides):
    values = {40001:101,40003:5,40006:901,40020:b'u_author',40021:b'10',
              40030:10,40033:20,40050:100}
    values.update(overrides)
    return b''.join(field(k,v) for k,v in values.items() if v is not None) + field(40800, field(45002,1)+field(45101,b'OPAQUE'))


class ExpandedTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(expanded, 'implementation missing')

    def test_zero_null_and_conflicting_outer_sequences_are_not_filtered(self):
        for outer, label in ((0,'zero'), (None,'null'), (88,'positive_conflict'), (5,'positive_match')):
            with self.subTest(outer=outer):
                db=database(True);self.addCleanup(db.close)
                host(db,body=quoted())
                db.execute('UPDATE group_msg_table SET [40850]=? WHERE [40001]=102',(outer,))
                result=expanded.diagnose(db,'10',{101:EXPECTED},0,200)
                self.assertEqual(result['bound_quote_targets'],1)
                self.assertEqual(result['quote_outer_'+label+'_hosts'],1)
                self.assertEqual(result['prior_projection_retained_targets'],int(outer==5))
                self.assertTrue(all(type(v) is int for v in result.values()))
                self.assertNotIn('PRIVATE',json.dumps(result))

    def test_other_group_partition_time_and_changed_anchor_are_excluded(self):
        db=database(True);self.addCleanup(db.close)
        host(db,partition='7',body=quoted());host(db,103,group='99',body=quoted())
        result=expanded.diagnose(db,'10',{101:EXPECTED},0,200)
        self.assertEqual(result['host_rows'],0)
        host(db,104,body=quoted())
        db.execute('UPDATE group_msg_table SET [40033]=21 WHERE [40001]=101')
        result=expanded.diagnose(db,'10',{101:EXPECTED},0,200)
        self.assertEqual(result['target_identity_conflict'],1)
        self.assertEqual(result['bound_quote_targets'],0)

    def test_fulltime_collision_and_multiple_hosts_reject_binding(self):
        db=database(True);self.addCleanup(db.close)
        host(db,body=quoted());host(db,103,body=quoted())
        result=expanded.diagnose(db,'10',{101:EXPECTED},0,200)
        self.assertEqual(result['quote_multiple_host_targets'],1)
        self.assertEqual(result['bound_quote_targets'],0)
        db.execute('DELETE FROM group_msg_table WHERE [40001]=103')
        db.execute('INSERT INTO group_msg_table ([40001],[40003],[40020],[40021],[40027],[40030],[40033],[40050]) '
                   'VALUES (104,5,\'u_other\',\'10\',7,10,30,9000)')
        result=expanded.diagnose(db,'10',{101:EXPECTED},0,200)
        self.assertEqual(result['quote_sequence_ambiguous_targets'],1)
        self.assertEqual(result['bound_quote_targets'],0)

    def test_cache_outer_direct_and_nested_shapes_are_distinct_metadata_only(self):
        for blob,label,nodes in ((content(),'direct_content',1),(field(40900,content()),'outer_wrapper',1),
                (field(40900,content()+field(40900,content())),'outer_wrapper',2)):
            result=expanded.inspect_cache(blob,[EXPECTED],{101:901})
            self.assertEqual(result['cache_'+label+'_blobs'],1)
            self.assertEqual(result['cache_identity_matches'],nodes)
            self.assertNotIn('OPAQUE',json.dumps(result))

    def test_cache_unknown_and_depth_limit_emit_no_partial_identity_success(self):
        raw=content()
        for _ in range(6):raw=field(40900,raw)
        result=expanded.inspect_cache(raw,[EXPECTED],{101:901})
        self.assertEqual(result['cache_limit_blobs'],1)
        self.assertEqual(result['cache_identity_matches'],0)

    def test_known_reference_metadata_survives_unknown_but_not_malformed(self):
        raw=b''.join(field(k,v) for k,v in ((40001,999),(40006,901),(40003,5),
             (40020,b'u_author'),(40050,100),(99999,1)))
        result=expanded.inspect_cache(field(40900,raw),[EXPECTED],{101:901})
        self.assertEqual(result['cache_identity_matches'],0)
        self.assertEqual(result['cache_reference_metadata_candidates'],1)
        self.assertEqual(result['cache_reference_candidate_missing_group_nodes'],1)
        self.assertEqual(result['cache_reference_candidate_local_id_conflict_nodes'],1)
        self.assertEqual(result['cache_reference_candidate_unknown_blobs'],1)
        for bad in (raw+b'\x80',raw+field(40006,901)):
            result=expanded.inspect_cache(field(40900,raw)+field(40900,bad),[EXPECTED],{101:901})
            self.assertEqual(result['cache_reference_metadata_candidates'],0)
            self.assertEqual(result['cache_malformed_blobs'],1)

    def test_reference_candidate_still_requires_time_uid_seq_and_available_reference(self):
        for raw in (content().replace(field(40050,100),field(40050,101)),
                    content().replace(field(40020,b'u_author'),field(40020,b'u_other')),
                    content().replace(field(40003,5),field(40003,6))):
            result=expanded.inspect_cache(field(40900,raw),[EXPECTED],{101:901})
            self.assertEqual(result['cache_reference_metadata_candidates'],0)

    def test_candidate_sink_is_atomic_and_duplicate_nodes_deduplicate_target(self):
        raw=content()+field(99999,1)
        sink=set();unknown={}
        result=expanded.inspect_cache(field(40900,raw)*2,[EXPECTED],{101:901},
                                      candidate_ids=sink,unknown_fields=unknown)
        self.assertEqual(result['cache_reference_metadata_candidates'],2)
        self.assertEqual(sink,{101})
        self.assertEqual(unknown,{(99999,0):2})
        for broken in (b'\x80',content()+field(40006,901)):
            sink=set();unknown={}
            result=expanded.inspect_cache(field(40900,raw)+field(40900,broken),[EXPECTED],{101:901},
                                          candidate_ids=sink,unknown_fields=unknown)
            self.assertEqual(sink,set())
            self.assertEqual(unknown,{})
            self.assertEqual(result['cache_reference_metadata_candidates'],0)
        deep=content()
        for _ in range(6):deep=field(40900,deep)
        sink=set();unknown={}
        result=expanded.inspect_cache(field(40900,raw)+deep,[EXPECTED],{101:901},
                                      candidate_ids=sink,unknown_fields=unknown)
        self.assertEqual(result['cache_limit_blobs'],1)
        self.assertEqual(sink,set())
        self.assertEqual(unknown,{})

    def test_distinct_cache_targets_are_split_by_bound_quote_intersection(self):
        db=database(True);self.addCleanup(db.close)
        host(db,body=quoted(),cache=field(40900,content()+field(99999,1)))
        result=expanded.diagnose(db,'10',{101:EXPECTED},0,200)
        self.assertEqual(result['cache_reference_candidate_targets'],1)
        self.assertEqual(result['cache_reference_candidates_with_bound_quote'],1)
        self.assertEqual(result['cache_reference_candidates_without_quote'],0)
        self.assertEqual(result['cache_candidate_unknown_tag_00'],99999)
        self.assertEqual(result['cache_candidate_unknown_wire_00'],0)
        self.assertEqual(result['cache_candidate_unknown_count_00'],1)
        db.execute('UPDATE group_msg_table SET [40800]=NULL WHERE [40001]=102')
        result=expanded.diagnose(db,'10',{101:EXPECTED},0,200)
        self.assertEqual(result['cache_reference_candidates_with_bound_quote'],0)
        self.assertEqual(result['cache_reference_candidates_without_quote'],1)

    def test_candidate_unknown_summary_caps_keys_and_never_outputs_values(self):
        db=database(True);self.addCleanup(db.close)
        raw=content()+b''.join(field(100000+i,b'SECRET') for i in range(70))
        host(db,cache=field(40900,raw))
        result=expanded.diagnose(db,'10',{101:EXPECTED},0,200)
        self.assertEqual(result['cache_candidate_unknown_keys'],64)
        self.assertEqual(result['cache_reference_candidate_unknown_overflow_fields'],6)
        self.assertNotIn('SECRET',json.dumps(result))
        self.assertTrue(all(type(v) is int for v in result.values()))
        result=expanded.inspect_cache(field(40900,content()+field(99999,1)),[EXPECTED],{101:901})
        self.assertEqual(result['cache_unknown_fields'],1)
        self.assertEqual(result['cache_identity_matches'],0)

    def test_global_budget_fail_does_not_return_partial_success(self):
        db=database(True);self.addCleanup(db.close);host(db,body=quoted())
        with patch.object(expanded,'MAX_TOTAL_BYTES',20):
            with self.assertRaisesRegex(expanded.source.OnlineError,'^EXPANDED_LIMIT$'):
                expanded.diagnose(db,'10',{101:EXPECTED},0,200)

    def test_oversize_fields_are_counted_not_parsed(self):
        db=database(True);self.addCleanup(db.close)
        host(db,body=b'x'*65537,cache=b'y'*65537)
        result=expanded.diagnose(db,'10',{101:EXPECTED},0,200)
        self.assertEqual(result['body_over_limit'],1)
        self.assertEqual(result['cache_over_limit'],1)
        self.assertEqual(result['payload_bytes_read'],0)
        self.assertEqual(result['bound_quote_targets'],0)

    def test_opaque_bytes_are_not_cache_edges_and_invalid_late_child_discards_matches(self):
        result=expanded.inspect_cache(field(40900,content()+field(41999,field(40900,content()))),
                                      [EXPECTED],{101:901})
        self.assertEqual(result['cache_nodes'],1)
        self.assertEqual(result['cache_identity_matches'],1)
        result=expanded.inspect_cache(field(40900,content())+field(40900,b'\x80'),[EXPECTED],{101:901})
        self.assertEqual(result['cache_malformed_blobs'],1)
        self.assertEqual(result['cache_identity_matches'],0)

    def test_run_sets_deadline_and_rolls_back_without_leaking_errors(self):
        db=database(True);self.addCleanup(db.close);db.commit()
        class Owned:
            approved_group='10'
            historical_nulls={101:EXPECTED}
            scope={'end_epoch_seconds':200}
            @contextlib.contextmanager
            def connect(self,name):yield db
        with patch.object(expanded.source.legacy.qualification.metadata,'resolve_group',return_value='10'):
            result=expanded.run(Owned())
        self.assertEqual(result['completed'],1)
        self.assertFalse(db.in_transaction)
        with patch.object(expanded.source.legacy.qualification.metadata,'resolve_group',return_value='10'), \
                patch.object(expanded,'diagnose',side_effect=ValueError('PRIVATE')):
            with self.assertRaisesRegex(expanded.source.OnlineError,'^EXPANDED_READ_FAILED$'):
                expanded.run(Owned())
        self.assertFalse(db.in_transaction)

    def test_no_host_repeats_no_partition_scan_per_target(self):
        db=database(True);self.addCleanup(db.close)
        calls=[];db.set_trace_callback(calls.append)
        expanded.diagnose(db,'10',{101:EXPECTED},0,200)
        scans=[s for s in calls if 'AS expanded_body' in s]
        self.assertEqual(len(scans),1)


if __name__=='__main__':unittest.main()
