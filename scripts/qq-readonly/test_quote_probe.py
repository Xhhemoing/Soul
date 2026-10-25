"""Synthetic SQLite/wire tests; never open a source account."""
import importlib.util
import contextlib
import json
import sqlite3
import traceback
import unittest
from unittest.mock import patch

spec = importlib.util.find_spec('quote_probe')
probe = None if spec is None else __import__('quote_probe')


def varint(n):
    out = bytearray()
    while n >= 128:
        out.append((n & 127) | 128); n >>= 7
    return bytes(out + bytes([n]))


def field(tag, value):
    return varint(tag * 8 + (2 if isinstance(value, bytes) else 0)) + (
        varint(len(value)) + value if isinstance(value, bytes) else varint(value))


EXPECTED = dict(id=101, seq=5, sender_uid='u_author', peer='10', group=10, author=20, time=100)


def quote(**changes):
    values = {47416: 101, 47402: 5, 47404: 100, 40020: b'u_author', 40021: b'10', 47403: 20}
    values.update(changes.get('values', {}))
    return field(40800, field(45002, 7) + b''.join(field(k, v) for k, v in values.items() if v is not None)
                 + changes.get('extra', b''))


def database(with_reference=False):
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE group_msg_table ([40001] INTEGER PRIMARY KEY,[40003],[40020],[40021],'
               '[40027],[40030],[40033],[40050],[40850],[40800],[40900])')
    db.execute('INSERT INTO group_msg_table VALUES (101,5,\'u_author\',\'10\',7,10,20,100,0,NULL,NULL)')
    if with_reference:
        db.execute('ALTER TABLE group_msg_table ADD COLUMN [40006]')
        db.execute('UPDATE group_msg_table SET [40006]=901 WHERE [40001]=101')
    return db


def host(db, ident=102, partition=7, group='10', body=None, cache=None):
    db.execute('INSERT INTO group_msg_table ([40001],[40003],[40020],[40021],[40027],[40030],'
               '[40033],[40050],[40850],[40800],[40900]) VALUES (?,?,?, ?,?, ?,?,?,?, ?,?)',
               (ident, 9, 'u_host', group, partition, int(group), 30, 150, 5, body, cache))


class QuoteProbeTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(probe, 'quote_probe implementation is missing')

    def test_only_direct_reference_fields_count_without_exposing_values(self):
        blob = quote(extra=field(47423, field(45002, 1) + field(45101, b'SECRET'))
                     + field(47413, b'SUMMARY')) + field(40800, field(45002, 1) + field(45101, b'HOST'))
        result = probe.inspect_blob(blob, EXPECTED, reference_id=101)
        self.assertEqual(result['id_match'], 1)
        self.assertEqual(result['uid_match'], 1)
        self.assertEqual(result['cached_elements_present'], 1)
        self.assertEqual(result['cached_direct45101_fields'], 1)
        self.assertEqual(result['host_direct45101_fields'], 1)
        self.assertTrue(all(type(v) is int for v in result.values()))
        self.assertNotIn('SECRET', json.dumps(result))
        self.assertNotIn('u_author', json.dumps(result))

    def test_missing_conflicting_duplicate_and_unverified_author_are_separate(self):
        result = probe.inspect_blob(quote(values={47416: None, 47404: 99, 47403: 21},
                                          extra=field(47402, 5)), EXPECTED)
        self.assertEqual(result['id_missing'], 1)
        self.assertEqual(result['time_conflict'], 1)
        self.assertEqual(result['seq_invalid'], 1)
        self.assertEqual(result['author_conflict'], 1)
        self.assertEqual(result['complete_reference_metadata_elements'], 0)

    def test_negative_int64_id_uses_twos_complement_not_false_conflict(self):
        expected = {**EXPECTED, 'id': -9}
        result = probe.inspect_blob(quote(values={47416: 2**64 - 9}), expected, reference_id=-9)
        self.assertEqual(result['id_match'], 1)
        self.assertEqual(result['id_conflict'], 0)

    def test_oversize_uid_rejected_before_returning_metadata_payload(self):
        db = database(); self.addCleanup(db.close)
        db.execute('UPDATE group_msg_table SET [40020]=? WHERE [40001]=101', ('x' * 65537,))
        with self.assertRaisesRegex(probe.source.OnlineError, '^METADATA_LIMIT$'):
            probe.diagnose(db, '10', {101: EXPECTED}, 0, 200)

    def test_aggregate_uid_metadata_budget_is_enforced(self):
        db = database(); self.addCleanup(db.close)
        host(db, body=quote())
        with patch.object(probe, 'MAX_TOTAL_BYTES', 12):
            with self.assertRaisesRegex(probe.source.OnlineError, '^METADATA_LIMIT$'):
                probe.diagnose(db, '10', {101: EXPECTED}, 0, 200)

    def test_unknown_wrapper_and_recall_cache_are_not_recursively_walked(self):
        blob = field(40800, field(45002, 7) + field(47400, quote())
                     + field(47710, field(45101, b'RECALL')))
        result = probe.inspect_blob(blob, EXPECTED)
        self.assertEqual(result['id_missing'], 1)
        self.assertEqual(result['unknown_fields'], 2)
        self.assertEqual(result['cached_direct45101_fields'], 0)

    def test_malformed_and_oversize_have_no_partial_field_counts(self):
        for blob in (quote() + b'\x80', b'x' * 65537):
            result = probe.inspect_blob(blob, EXPECTED)
            self.assertEqual(result['id_match'], 0)
            self.assertEqual(result['malformed_blobs'] + result['over_limit_blobs'], 1)

    def test_scoped_sql_rechecks_identity_and_counts_only_typed_partition(self):
        db = database(); self.addCleanup(db.close)
        host(db, body=quote())
        host(db, 103, '7', body=quote())
        host(db, 104, 7, '99', body=quote())
        result = probe.diagnose(db, '10', {101: EXPECTED}, 0, 200)
        self.assertEqual(result['candidate_hosts'], 1)
        self.assertEqual(result['current_null_targets'], 1)
        self.assertEqual(result['target_sequence_unique'], 1)
        self.assertEqual(result['id_unavailable'], 1)
        self.assertEqual(result['qualification_not_run'], 1)

    def test_whole_group_sequence_collision_outside_window_blocks_payload_read(self):
        db = database(); self.addCleanup(db.close)
        host(db, body=quote())
        db.execute('INSERT INTO group_msg_table VALUES (103,5,\'u_other\',\'10\',7,10,30,9999,0,NULL,NULL)')
        result = probe.diagnose(db, '10', {101: EXPECTED}, 0, 200)
        self.assertEqual(result['target_sequence_ambiguous'], 1)
        self.assertEqual(result['candidate_hosts'], 0)
        self.assertEqual(result['id_match'], 0)

    def test_thousand_targets_without_hosts_use_one_partition_scan(self):
        db = database(); self.addCleanup(db.close)
        db.execute('DELETE FROM group_msg_table')
        historical = {}
        for seq in range(1, 1001):
            ident = 10000 + seq
            db.execute('INSERT INTO group_msg_table VALUES (?,?,\'u_author\',\'10\',7,10,20,100,0,NULL,NULL)',
                       (ident, seq))
            historical[ident] = {**EXPECTED, 'id': ident, 'seq': seq}
        queries = []
        db.set_trace_callback(queries.append)
        result = probe.diagnose(db, '10', historical, 0, 200)
        scans = [sql for sql in queries if "typeof([40850])='integer'" in sql]
        uniqueness = [sql for sql in queries if "AND [40003]=" in sql]
        self.assertEqual(len(scans), 1)
        self.assertEqual(len(uniqueness), 0)
        self.assertEqual(result['candidate_hosts'], 0)
        self.assertEqual(result['current_null_targets'], 1000)

    def test_uniqueness_queries_are_only_for_targets_with_candidate_hosts(self):
        db = database(); self.addCleanup(db.close)
        db.execute('DELETE FROM group_msg_table')
        historical = {}
        for seq in range(1, 1001):
            ident = 10000 + seq
            db.execute('INSERT INTO group_msg_table VALUES (?,?,\'u_author\',\'10\',7,10,20,100,0,NULL,NULL)',
                       (ident, seq))
            historical[ident] = {**EXPECTED, 'id': ident, 'seq': seq}
        for seq in (1, 500, 1000):
            db.execute('INSERT INTO group_msg_table VALUES (?,?,\'u_host\',\'10\',7,10,30,150,?,NULL,NULL)',
                       (20000 + seq, 2000 + seq, seq))
        queries = []
        db.set_trace_callback(queries.append)
        result = probe.diagnose(db, '10', historical, 0, 200)
        scans = [sql for sql in queries if '[40850]>0' in sql]
        uniqueness = [sql for sql in queries if "AND [40003]=" in sql]
        self.assertEqual(len(scans), 1)
        self.assertEqual(len(uniqueness), 3)
        self.assertEqual(result['candidate_hosts'], 3)
        self.assertEqual(result['target_sequence_not_checked'], 997)

    def test_changed_anchor_and_multiple_hosts_never_count_unique_projection(self):
        db = database(); self.addCleanup(db.close)
        host(db, body=quote()); host(db, 103, body=quote())
        result = probe.diagnose(db, '10', {101: EXPECTED}, 0, 200)
        self.assertEqual(result['multiple_host_targets'], 1)
        self.assertEqual(result['unique_host_metadata_targets'], 0)
        db.execute('UPDATE group_msg_table SET [40033]=21 WHERE [40001]=101')
        result = probe.diagnose(db, '10', {101: EXPECTED}, 0, 200)
        self.assertEqual(result['target_identity_conflict'], 1)
        self.assertEqual(result['candidate_hosts'], 0)

    def test_cache_requires_full_target_identity_not_host_reply(self):
        db = database(); self.addCleanup(db.close)
        content = b''.join(field(k, v) for k, v in ((40001,101),(40003,5),(40020,b'u_author'),
            (40021,b'10'),(40030,10),(40033,20),(40050,100))) + field(40800, field(45002,1)+field(45101,b'CACHED'))
        host(db, body=quote(), cache=field(40900, content))
        result = probe.diagnose(db, '10', {101: EXPECTED}, 0, 200)
        self.assertEqual(result['cache_matched_cache_copy'], 1)
        self.assertNotIn('CACHED', json.dumps(result))

    def test_reference_id_is_40006_and_missing_group_peer_allows_scoped_projection(self):
        db = database(True); self.addCleanup(db.close)
        body = quote(values={47416: 901, 40021: None}, extra=field(47423,
                     field(45002, 1) + field(45101, 'fixture'.encode())))
        host(db, body=body)
        result = probe.diagnose(db, '10', {101: EXPECTED}, 0, 200)
        self.assertEqual(result['id_match'], 1)
        self.assertEqual(result['id_conflict'], 0)
        self.assertEqual(result['peer_missing'], 1)
        self.assertEqual(result['bound_quote_projection_rows'], 1)
        self.assertEqual(result['bound_quote_projection_characters_total'], 7)
        self.assertEqual(result['primary_missing_targets'], 1)
        self.assertEqual(result['qualification_not_run'], 1)
        self.assertNotIn('fixture', json.dumps(result))
        projected = probe.project_quote(body, EXPECTED, 901)
        self.assertEqual(projected.text, 'fixture')
        self.assertEqual(projected.reason, 'matched_quote_projection')
        self.assertNotIn('fixture', repr(projected))

    def test_no_40006_is_unavailable_not_local_id_conflict(self):
        db = database(); self.addCleanup(db.close)
        host(db, body=quote(values={47416: 901}))
        result = probe.diagnose(db, '10', {101: EXPECTED}, 0, 200)
        self.assertEqual(result['id_unavailable'], 1)
        self.assertEqual(result['id_conflict'], 0)
        self.assertEqual(result['bound_quote_projection_rows'], 0)

    def test_projection_rejects_unknown_duplicate_invalid_utf8_and_summary_only(self):
        variants = [field(45002, 1) + field(45101, b'ok') + field(99999, 1),
                    field(45002, 1) + field(45101, b'a') + field(45101, b'b'),
                    field(45002, 1) + field(45101, b'\xff')]
        for nested in variants:
            projected = probe.project_quote(quote(values={47416: 901}, extra=field(47423, nested)),
                                            EXPECTED, 901)
            self.assertIsNone(projected.text)
        self.assertIsNone(probe.project_quote(quote(extra=field(47413, b'summary')), EXPECTED, 101).text)

    def test_multiple_hosts_never_count_bound_quote_projection(self):
        db = database(True); self.addCleanup(db.close)
        body = quote(values={47416: 901}, extra=field(47423, field(45002, 1) + field(45101, b'text')))
        host(db, body=body); host(db, 103, body=body)
        result = probe.diagnose(db, '10', {101: EXPECTED}, 0, 200)
        self.assertEqual(result['bound_quote_projection_rows'], 0)

    def test_over_limit_payload_not_loaded(self):
        db = database(); self.addCleanup(db.close)
        host(db, body=b'x' * 65537)
        result = probe.diagnose(db, '10', {101: EXPECTED}, 0, 200)
        self.assertEqual(result['host_body_over_limit'], 1)
        self.assertEqual(result['payload_bytes_read'], 0)

    def test_total_budget_rejects_before_loading_next_host_payload(self):
        db = database(); self.addCleanup(db.close)
        payload = field(40800, field(45002, 1) + field(45101, b'x' * 70))
        host(db, body=payload); host(db, 103, body=payload)
        reads = []
        db.set_trace_callback(lambda sql: reads.append(sql) if sql.startswith('SELECT CASE WHEN') else None)
        with patch.object(probe, 'MAX_TOTAL_BYTES', 150):
            with self.assertRaisesRegex(probe.source.OnlineError, '^TEXT_LIMIT$'):
                probe.diagnose(db, '10', {101: EXPECTED}, 0, 200)
        self.assertEqual(len(reads), 1)

    def test_summary_and_recursive_cache_text_cannot_complete_identity(self):
        blob = quote(values={47416: None}, extra=field(47413, b'SUMMARY')
                     + field(47710, quote()))
        result = probe.inspect_blob(blob, EXPECTED)
        self.assertEqual(result['id_missing'], 1)
        self.assertEqual(result['complete_reference_metadata_elements'], 0)
        self.assertEqual(result['cached_direct45101_fields'], 0)

    def test_run_uses_existing_authorization_and_rolls_back_on_success(self):
        db = database(); self.addCleanup(db.close)
        host(db, body=quote()); db.commit()
        db.execute('PRAGMA query_only=ON')
        class Owned:
            approved_group = '10'
            historical_nulls = {101: EXPECTED}
            scope = {'end_epoch_seconds': 200}
            @contextlib.contextmanager
            def connect(self, name):
                self.opened.append(name)
                yield db
        owned = Owned(); owned.opened = []
        with patch.object(probe.source.legacy.qualification.metadata, 'resolve_group', return_value='10'):
            result = probe.run(owned)
        self.assertEqual(owned.opened, ['group_info.db', 'nt_msg.db'])
        self.assertFalse(db.in_transaction)
        self.assertEqual(result['candidate_hosts'], 1)
        self.assertEqual(result['primary_missing_targets'], 1)
        self.assertTrue(all(type(v) is int for v in result.values()))

    def test_run_group_mismatch_never_opens_messages(self):
        class Owned:
            approved_group = '10'
            historical_nulls = {101: EXPECTED}
            scope = {}
            @contextlib.contextmanager
            def connect(self, name):
                self.opened.append(name)
                yield None
        owned = Owned(); owned.opened = []
        with patch.object(probe.source.legacy.qualification.metadata, 'resolve_group', return_value='99'):
            with self.assertRaisesRegex(probe.source.OnlineError, '^GROUP_MAPPING_CONFLICT$'):
                probe.run(owned)
        self.assertEqual(owned.opened, ['group_info.db'])

    def test_run_rolls_back_and_sanitizes_unexpected_errors(self):
        db = database(); self.addCleanup(db.close); db.commit()
        class Owned:
            approved_group = '10'
            historical_nulls = {101: EXPECTED}
            scope = {'end_epoch_seconds': 200}
            @contextlib.contextmanager
            def connect(self, name):
                yield db
        with patch.object(probe.source.legacy.qualification.metadata, 'resolve_group', return_value='10'), \
                patch.object(probe, 'diagnose', side_effect=ValueError('SENSITIVE')):
            with self.assertRaisesRegex(probe.source.OnlineError, '^QUOTE_PROBE_FAILED$') as caught:
                probe.run(Owned())
        self.assertFalse(db.in_transaction)
        self.assertNotIn('SENSITIVE', str(caught.exception))
        self.assertNotIn('SENSITIVE', ''.join(traceback.format_exception(caught.exception)))


if __name__ == '__main__':
    unittest.main()
