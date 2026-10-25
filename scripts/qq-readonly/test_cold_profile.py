"""Synthetic cold-stage measurements; never open QQ files or configuration."""
import contextlib
import io
import json
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

try:
    import cold_profile as cold
except ModuleNotFoundError as error:
    if error.name != 'cold_profile':
        raise
    cold = None


SECRET = 'SYNTHETIC PRIVATE NAME UID BODY'


class ColdProfileTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(cold, 'cold_profile implementation is missing')
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.execute('CREATE TABLE group_msg_table ([40001] INTEGER,[40003] INTEGER,[40020] TEXT,[40021] TEXT,[40027] INTEGER,[40030] INTEGER,[40033] INTEGER,[40050] INTEGER,[40800] BLOB)')
        self.db.execute('CREATE INDEX "PRIVATE INDEX NAME" ON group_msg_table ([40021] COLLATE BINARY,[40050])')
        self.db.executemany('INSERT INTO group_msg_table VALUES (?,?,?,?,?,?,?,?,?)', [
            (1,1,SECRET,'10',7,10,2,100,None), (2,2,SECRET,'10',7,10,2,110,None),
            (2,2,SECRET,'10',7,10,2,110,None), (3,3,SECRET,'99',9,99,2,120,None),
            (4,4,SECRET,'10',7,10,2,130,b'not NULL')])
        self.stack.enter_context(patch.object(cold.source.legacy.reader, 'inside', lambda path, root: path))
        self.stack.enter_context(patch.object(cold.source.legacy.reader, 'native_stderr_suppressed', contextlib.nullcontext))
        self.stack.enter_context(patch.object(cold.source.legacy.qualification.metadata, 'resolve_group', lambda db, cfg: '10'))
        self.saved_resolve = cold.source.legacy.qualification.metadata.resolve_group

    def owned(self, *, fail_execute=False, fail_iterate=False):
        db = self.db

        class Connection:
            def execute(inner, sql, parameters=()):
                is_null = sql.startswith('SELECT ') and 'IS NULL' in sql
                if is_null and fail_execute:
                    raise RuntimeError(SECRET)
                cursor = db.execute(sql, parameters)
                if is_null and fail_iterate:
                    class BrokenCursor:
                        def __iter__(self):
                            yield next(cursor)
                            raise RuntimeError(SECRET)
                    return BrokenCursor()
                return cursor

            def close(inner):
                pass

        self.stack.enter_context(patch.object(cold.source.legacy.reader, 'open_readonly', lambda *args: Connection()))
        self.saved_open = cold.source.legacy.reader.open_readonly
        bundle = {'summary': {'kind':'online_acquisition', **dict.fromkeys(cold.source.SUMMARY_COUNTS, 0)},
                  'source_rows_preview':[{'body':SECRET}], 'fts_source':{'state':'not_requested'}}
        source = cold.source

        class Owned:
            def __init__(inner):
                inner._last_bundle = None
                inner._key = 'synthetic-key'
                inner.api = None
                inner.scope = {'work_dir':'synthetic/work', 'end_epoch_seconds':1000}
                inner.historical_nulls = None
                inner.refreshes = inner.closes = 0

            @contextlib.contextmanager
            def connect(inner, name):
                yield Connection()

            def read_historical_nulls(inner, group):
                return source.OnlineReader.read_historical_nulls(inner, group)

            def refresh(inner):
                inner.refreshes += 1
                with contextlib.closing(source.legacy.reader.open_readonly(Path('synthetic/group_info.db'), inner._key, None)) as original:
                    group = source.legacy.qualification.metadata.resolve_group(original, inner.scope)
                with inner.connect('group_info.db') as current:
                    source.legacy.qualification.metadata.resolve_group(current, inner.scope)
                inner.historical_nulls = inner.read_historical_nulls(group)
                inner._last_bundle = bundle
                return bundle

            def close(inner):
                inner._key = None
                inner.closes += 1

        return Owned(), bundle

    def assert_restored(self, owned):
        self.assertIs(cold.source.legacy.reader.open_readonly, self.saved_open)
        self.assertIs(cold.source.legacy.qualification.metadata.resolve_group, self.saved_resolve)
        self.assertNotIn('read_historical_nulls', vars(owned))
        self.assertNotIn('connect', vars(owned))

    def test_success_measures_actual_execute_full_iteration_and_unique_rows(self):
        owned, bundle = self.owned()
        record = cold.run(owned)
        self.assertEqual(record['status'], 'OK')
        self.assertIsNone(record['error'])
        self.assertEqual(owned.refreshes, 1)
        init = record['initialization']
        for phase in ('original_group_resolve','current_group_resolve','historical_null_total'):
            self.assertEqual(init[phase]['calls'], 1)
            self.assertEqual(init[phase]['completed'], 1)
            self.assertEqual(init[phase]['failed'], 0)
            self.assertGreaterEqual(init[phase]['ms'], 0)
        sql = init['historical_null_sql']
        self.assertEqual((sql['calls'], sql['execute_completed'], sql['execute_failed']), (1,1,0))
        self.assertEqual((sql['iterate_completed'], sql['iterate_failed']), (1,0))
        self.assertEqual((sql['seen_rows'], sql['unique_rows']), (3,2))
        self.assertEqual(sql['plan']['state'], 'available')
        self.assertEqual(sql['plan']['peer_index_search'], 1)
        self.assertEqual(sql['indexes']['state'], 'available')
        self.assertEqual({row['column'] for row in sql['indexes']['columns']}, {'40021','40050',None})
        self.assertEqual(bundle, {})
        self.assertIsNone(owned._last_bundle)
        self.assertNotIn(SECRET, json.dumps(record))
        self.assertNotIn('PRIVATE INDEX NAME', json.dumps(record))
        self.assert_restored(owned)

    def test_execute_failure_keeps_completed_stage_counters_without_raw_error(self):
        owned, _ = self.owned(fail_execute=True)
        record = cold.run(owned)
        self.assertEqual(record['status'], 'FAILED')
        self.assertEqual(record['error'], 'COLD_PROFILE_FAILED')
        self.assertIsNone(record['sample'])
        init = record['initialization']
        self.assertEqual(init['original_group_resolve']['completed'], 1)
        self.assertEqual(init['historical_null_total']['failed'], 1)
        self.assertEqual(init['historical_null_sql']['execute_failed'], 1)
        self.assertEqual(init['historical_null_sql']['seen_rows'], 0)
        self.assertNotIn(SECRET, json.dumps(record))
        self.assert_restored(owned)

    def test_iteration_failure_retains_seen_unique_rows_and_restores_patches(self):
        owned, _ = self.owned(fail_iterate=True)
        record = cold.run(owned)
        self.assertEqual(record['status'], 'FAILED')
        sql = record['initialization']['historical_null_sql']
        self.assertEqual(sql['execute_completed'], 1)
        self.assertEqual(sql['iterate_failed'], 1)
        self.assertEqual((sql['seen_rows'],sql['unique_rows']), (1,1))
        self.assertNotIn(SECRET, json.dumps(record))
        self.assert_restored(owned)

    def test_unknown_plan_and_nonnumeric_index_columns_are_safely_classified(self):
        owned, _ = self.owned()
        self.db.execute('CREATE INDEX expression_private ON group_msg_table (lower([40020])) WHERE [40800] IS NULL')
        original_open = self.saved_open

        class UnknownPlan:
            def __init__(inner, connection):
                inner.connection = connection

            def execute(inner, sql, parameters=()):
                if sql.startswith('EXPLAIN QUERY PLAN '):
                    return iter([(0,0,0,SECRET)])
                return inner.connection.execute(sql, parameters)

            def close(inner):
                inner.connection.close()

        with patch.object(cold.source.legacy.reader, 'open_readonly', side_effect=lambda *args: UnknownPlan(original_open(*args))):
            record = cold.run(owned)
        sql = record['initialization']['historical_null_sql']
        self.assertEqual(sql['plan']['state'], 'unavailable')
        self.assertEqual(sql['plan']['peer_index_search'], 0)
        self.assertTrue(any(row['partial'] == 1 for row in sql['indexes']['columns']))
        for row in sql['indexes']['columns']:
            self.assertTrue(row['column'] is None or row['column'].isascii() and row['column'].isdigit())
            self.assertIn(row['collation'], ('BINARY','NOCASE','RTRIM','other','unknown'))
        self.assertNotIn(SECRET, json.dumps(record))
        self.assertNotIn('expression_private', json.dumps(record))

    def test_cli_one_run_always_closes_and_preserves_failure_measurements(self):
        owned, _ = self.owned()
        partial = {'status':'FAILED','error':'COLD_PROFILE_FAILED','sample':None,
                   'initialization':cold.empty_initialization()}
        partial['initialization']['historical_null_sql']['seen_rows'] = 7
        output = io.StringIO()
        with patch.object(sys, 'argv', ['cold_profile.py']), \
             patch.object(sys, 'stdin', SimpleNamespace(buffer=io.BytesIO(b'synthetic'), isatty=lambda:False)), \
             patch.object(cold.source.legacy.qualification, 'key_from_stdin', return_value='synthetic-key'), \
             patch.object(cold.source, 'load_config', return_value=({},'synthetic','synthetic')), \
             patch.object(cold.source, 'OnlineReader', return_value=owned), \
             patch.object(cold, 'run', return_value=partial) as measured, \
             contextlib.redirect_stdout(output):
            result = cold.main()
        self.assertEqual(result, 1)
        self.assertEqual(measured.call_count, 1)
        self.assertEqual(owned.closes, 1)
        self.assertIsNone(owned._key)
        self.assertEqual(json.loads(output.getvalue())['initialization']['historical_null_sql']['seen_rows'], 7)


if __name__ == '__main__':
    unittest.main()
