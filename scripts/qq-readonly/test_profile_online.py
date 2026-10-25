"""Synthetic reader and in-memory ordinary-table profiling only."""
import contextlib
import io
import json
import sqlite3
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

try:
    import profile_online as profiler
except ModuleNotFoundError as error:
    if error.name != 'profile_online':
        raise
    profiler = None


SECRET = 'SYNTHETIC PRIVATE BODY AND SQL PARAMETER'


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(profiler, 'profile_online implementation is missing')
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.execute('''CREATE TABLE group_msg_fts (
            "40001" INTEGER PRIMARY KEY,"40003" INTEGER,"40010" INTEGER,
            "40020" TEXT,"40021" TEXT,"40027" INTEGER,"40050" INTEGER,"41701" TEXT)''')
        self.db.execute('INSERT INTO group_msg_fts VALUES (1,2,2,\'uid\',\'peer\',3,4,?)', (SECRET,))
        source = profiler.source
        self.stack.enter_context(patch.object(source, '_select_rows', lambda *args, **kwargs: [SECRET, SECRET]))
        self.stack.enter_context(patch.object(source, '_storage', lambda row: SimpleNamespace(body=SECRET)))
        self.stack.enter_context(patch.object(source, '_cached_candidates', lambda rows: ({}, {})))
        self.stack.enter_context(patch.object(source.legacy.reader, 'native_stderr_suppressed', contextlib.nullcontext))
        self.stack.enter_context(patch.object(source.legacy.reader, 'open_readonly', lambda *args: self.db))
        self.saved = (source._select_rows, source._storage, source._cached_candidates,
                      profiler.fts_projection.read_fts_projections, profiler.fts_projection._query,
                      source.legacy.reader.open_readonly)

    def owned(self, *, fail=False, connection=None, legacy_open=False):
        source, db = profiler.source, self.db if connection is None else connection
        bundle = {
            'summary': {'kind': 'online_acquisition', 'window_rows': 2, 'owner_rows': 1,
                        'direct_text_rows': 1, 'primary_body_missing_rows': 1,
                        'undecoded_blob_rows': 0, 'after_old_snapshot_rows': 1,
                        'cached_candidate_rows': 0},
            'storage_diagnostics': {'window_rows': 2, 'storage_null_rows': 1, 'SECRET': SECRET},
            'cache_candidates': {'attempted': 1, 'matched_cache_copy': 0, 'unavailable': 1, 'SECRET': SECRET},
            'historical_null_comparison': {'original_null_rows': 1, 'online_still_null_rows': 1, 'SECRET': SECRET},
            'fts_source': {'state': 'available', 'window_projection_rows': 1,
                           'counts': {'window_rows': 1, 'matched_text_projection_rows': 1, 'SECRET': SECRET},
                           'original_counts': None, 'SECRET': SECRET},
            'source_rows_preview': [{'direct_text': SECRET, 'fts_text': SECRET}],
            'observed_at': SECRET,
        }

        class Owned:
            def __init__(inner):
                inner._last_bundle = None
                inner.calls = inner.closes = 0

            @contextlib.contextmanager
            def connect(inner, name):
                yield db

            def refresh(inner):
                inner.calls += 1
                inner._last_bundle = bundle
                print(SECRET)
                if fail:
                    raise RuntimeError(SECRET)
                if legacy_open:
                    source.legacy.reader.open_readonly(source.Path('synthetic/group_info.db'), SECRET, None)
                    source.legacy.reader.open_readonly(source.Path('synthetic/nt_msg.db'), SECRET, None)
                with inner.connect('group_info.db'):
                    pass
                with inner.connect('nt_msg.db') as messages:
                    rows = source._select_rows(messages, 'peer', 0, 4)
                    for row in rows:
                        source._storage(row)
                        source._storage(row)
                    source._cached_candidates(rows)
                with inner.connect('group_msg_fts.db') as fts_db:
                    profiler.fts_projection.read_fts_projections(fts_db, {
                        1: {'id': 1, 'seq': 2, 'peer': 'peer', 'sender_uid': 'uid', 'time': 4, 'partition': 3}})
                return bundle

            def close(inner):
                inner.closes += 1

        return Owned(), bundle, bundle['source_rows_preview']

    def assert_restored(self, owned):
        source = profiler.source
        self.assertEqual((source._select_rows, source._storage, source._cached_candidates,
                          profiler.fts_projection.read_fts_projections, profiler.fts_projection._query,
                          source.legacy.reader.open_readonly), self.saved)
        self.assertNotIn('connect', vars(owned))
        self.assertIsNone(owned._last_bundle)

    def test_one_refresh_records_real_calls_and_detaches_all_body_references(self):
        owned, bundle, rows = self.owned()
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            record = profiler.profile_refresh(owned)
        self.assertEqual(owned.calls, 1)
        self.assertEqual(output.getvalue(), '')
        self.assertEqual(bundle, {})
        self.assertEqual(rows, [])
        self.assert_restored(owned)
        self.assertEqual(record['timings']['select_rows']['calls'], 1)
        self.assertEqual(record['timings']['select_rows']['rows'], 2)
        self.assertEqual(record['timings']['select_by_kind']['window']['calls'],1)
        self.assertEqual(record['timings']['select_by_kind']['historical_ids']['calls'],0)
        self.assertEqual(record['timings']['storage']['calls'], 4)
        self.assertEqual(record['timings']['cached_candidates']['calls'], 1)
        self.assertEqual(record['timings']['fts']['calls'], 1)
        self.assertEqual(record['plans']['metadata']['samples'], 1)
        self.assertEqual(record['plans']['text']['samples'], 1)
        self.assertEqual(record['plans']['metadata']['unavailable'], 0)
        for metrics in record['timings']['connection_open'].values():
            self.assertEqual(metrics['calls'], 1)
            self.assertGreaterEqual(metrics['ms'], 0)
        self.assertNotIn(SECRET, json.dumps(record))
        self.assertNotIn('SECRET', json.dumps(record))

    def test_cold_snapshot_opens_share_fixed_library_counters_without_path_or_key(self):
        owned, _, _ = self.owned(legacy_open=True)
        record = profiler.profile_refresh(owned)
        opens = record['timings']['connection_open']
        self.assertEqual(opens['group_info']['calls'], 2)
        self.assertEqual(opens['nt_msg']['calls'], 2)
        self.assertEqual(opens['group_msg_fts']['calls'], 1)
        self.assertNotIn('synthetic/', json.dumps(record))
        self.assertNotIn(SECRET, json.dumps(record))
        self.assert_restored(owned)

    def test_refresh_and_summary_failures_restore_patches_and_clear_retained_bundle(self):
        for failure in ('refresh', 'summary'):
            with self.subTest(failure=failure):
                owned, bundle, rows = self.owned(fail=failure == 'refresh')
                if failure == 'summary':
                    bundle['summary']['unapproved'] = SECRET
                with self.assertRaisesRegex(profiler.ProfileError, '^PROFILE_FAILED$'):
                    profiler.profile_refresh(owned)
                self.assertEqual(bundle, {})
                self.assertEqual(rows, [])
                self.assert_restored(owned)

    def test_explain_details_and_errors_emit_only_fixed_plan_flags(self):
        db = self.db

        class Plans:
            def execute(inner, sql, parameters=()):
                if sql.startswith('EXPLAIN QUERY PLAN '):
                    return iter([(1, 0, 0, 'SEARCH group_msg_fts USING INTEGER PRIMARY KEY (rowid=?)'),
                                 (2, 0, 0, 'SEARCH group_msg_fts USING INDEX PRIVATE_INDEX (40027=?)'),
                                 (3, 0, 0, 'SCAN group_msg_fts'),
                                 (4, 0, 0, 'USE TEMP B-TREE FOR GROUP BY')])
                return db.execute(sql, parameters)

        owned, _, _ = self.owned(connection=Plans())
        record = profiler.profile_refresh(owned)
        for plan in (record['plans'][name] for name in ('metadata','text')):
            for name in ('primary_key_search', 'partition_index_search', 'full_scan', 'temp_btree'):
                self.assertEqual(plan[name], 1)
        self.assertNotIn('PRIVATE_INDEX', json.dumps(record))

        class Unavailable:
            def execute(inner, sql, parameters=()):
                if sql.startswith('EXPLAIN QUERY PLAN '):
                    raise RuntimeError(SECRET)
                return db.execute(sql, parameters)

        owned, _, _ = self.owned(connection=Unavailable())
        record = profiler.profile_refresh(owned)
        self.assertEqual(record['plans']['metadata']['unavailable'], 1)
        self.assertEqual(record['plans']['text']['unavailable'], 1)
        self.assertNotIn(SECRET, json.dumps(record))

    def test_unknown_state_and_extra_fields_cannot_be_copied_to_record(self):
        owned, bundle, _ = self.owned()
        bundle['fts_source']['state'] = SECRET
        bundle['fts_source']['window_projection_rows'] = SECRET
        record = profiler.profile_refresh(owned)
        self.assertEqual(record['fts']['state'], 'unknown')
        self.assertNotIn('window_projection_rows', record['fts'])
        self.assertNotIn(SECRET, json.dumps(record))

    def test_unrecognized_or_empty_plan_is_unavailable_without_guessed_flags(self):
        db = self.db
        for detail in (None, 'UNRECOGNIZED FUTURE ENGINE PLAN'):
            with self.subTest(detail=detail):
                class UnknownPlan:
                    def execute(inner, sql, parameters=()):
                        if sql.startswith('EXPLAIN QUERY PLAN '):
                            return iter([] if detail is None else [(1, 0, 0, detail)])
                        return db.execute(sql, parameters)

                owned, _, _ = self.owned(connection=UnknownPlan())
                record = profiler.profile_refresh(owned)
                for plan in (record['plans'][name] for name in ('metadata','text')):
                    self.assertEqual(plan['unavailable'], 1)
                    self.assertTrue(all(plan[name] == 0 for name in (
                        'primary_key_search', 'partition_index_search', 'full_scan', 'temp_btree')))

    def test_fts_failure_after_actual_query_patch_restores_inner_and_outer_functions(self):
        owned, bundle, rows = self.owned()
        original_query = profiler.fts_projection._query

        def failing(connection, targets):
            profiler.fts_projection._query([1], text=False)
            raise RuntimeError(SECRET)

        with patch.object(profiler.fts_projection, 'read_fts_projections', failing):
            with self.assertRaisesRegex(profiler.ProfileError, '^PROFILE_FAILED$'):
                profiler.profile_refresh(owned)
            self.assertIs(profiler.fts_projection._query, original_query)
            self.assertIs(profiler.fts_projection.read_fts_projections, failing)
        self.assertEqual(bundle, {})
        self.assertEqual(rows, [])
        self.assert_restored(owned)

    def test_cli_reads_original_key_parser_runs_two_samples_and_closes_without_body_output(self):
        owned, _, _ = self.owned()
        calls = []
        fake_stdin = SimpleNamespace(buffer=io.BytesIO(b'SYNTHETIC KEY'), isatty=lambda: False)
        output = io.StringIO()
        with patch.object(sys, 'stdin', fake_stdin), patch.object(sys, 'argv', ['profile_online.py']), \
             patch.object(profiler.source.legacy.qualification, 'key_from_stdin', side_effect=lambda stream: calls.append('key') or 'synthetic-key'), \
             patch.object(profiler.source, 'load_config', side_effect=lambda: calls.append('config') or ({}, 'synthetic', 'synthetic')), \
             patch.object(profiler.source, 'OnlineReader', side_effect=lambda *args: calls.append('owned') or owned), \
             patch.object(profiler, 'profile_refresh', side_effect=[{'status': 'OK'}, {'status': 'OK'}]) as measured, \
             contextlib.redirect_stdout(output):
            result = profiler.main()
        self.assertEqual(result, 0)
        self.assertEqual(calls, ['key', 'config', 'owned'])
        self.assertEqual(measured.call_count, 2)
        self.assertEqual(owned.closes, 1)
        self.assertEqual(json.loads(output.getvalue()), {'status': 'OK', 'samples': [{'status': 'OK'}, {'status': 'OK'}]})
        self.assertNotIn(SECRET, output.getvalue())

    def test_cli_failure_has_fixed_error_nonzero_exit_and_closes(self):
        owned, _, _ = self.owned()
        output = io.StringIO()
        fake_stdin = SimpleNamespace(buffer=io.BytesIO(b'SYNTHETIC KEY'), isatty=lambda: False)
        with patch.object(sys, 'stdin', fake_stdin), patch.object(sys, 'argv', ['profile_online.py']), \
             patch.object(profiler.source.legacy.qualification, 'key_from_stdin', return_value='synthetic-key'), \
             patch.object(profiler.source, 'load_config', return_value=({}, 'synthetic', 'synthetic')), \
             patch.object(profiler.source, 'OnlineReader', return_value=owned), \
             patch.object(profiler, 'profile_refresh', side_effect=RuntimeError(SECRET)), \
             contextlib.redirect_stdout(output):
            result = profiler.main()
        self.assertEqual(result, 1)
        self.assertEqual(owned.closes, 1)
        self.assertEqual(json.loads(output.getvalue()), {'status': 'FAILED', 'error': 'PROFILE_FAILED'})


if __name__ == '__main__':
    unittest.main()
