"""Shared online callback acceptance; all data is synthetic."""
import sqlite3
import unittest
from unittest.mock import patch

import online_source as source
from test_snapshot_source import blob


class R4HandoffTests(unittest.TestCase):
    def fixture(self, primary='PRIMARY KEY ([40001])', id_type='INTEGER'):
        db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(db.close)
        db.execute(f'CREATE TABLE group_msg_table ([40001] {id_type},[40003],[40020],[40021],[40027],[40030],[40033],[40050],[40850],[40800],[40900],{primary})')
        db.executemany('INSERT INTO group_msg_table VALUES (?,?,?,?,?,?,?,?,?,?,?)', [
            (1, 1, 'u2', '10', 7, 10, '2', 1000, 0, blob(1, '目标合成文字'), None),
            (2, 2, 'u1', '10', 7, 10, '1', 1010, 1, blob(1, '本人合成回复'), None),
            (3, 3, 'u9', '99', 7, 99, '9', 1005, 0, blob(1, '别群隔离哨兵'), None)])
        return db

    def test_callback_receives_same_scoped_rows_in_one_transaction_without_rescan(self):
        db = self.fixture()
        seen = []
        original_select = source._select_rows
        def select(*args, **kwargs):
            result = original_select(*args, **kwargs)
            seen.append(result)
            return result
        def build(rows, *, group, self_id, end):
            self.assertTrue(db.in_transaction)
            self.assertEqual((group, self_id, end), ('10', '1', 605000))
            self.assertEqual(len(seen), 1)
            self.assertIs(rows, seen[0])
            self.assertEqual([row[0] for row in rows], [1, 2])
            return {'synthetic_callback_completed': True}
        with patch.object(source, '_select_rows', side_effect=select):
            result = source.read_window(db, '10', '1', end=605000, old_end=1050, candidate_builder=build)
        self.assertEqual(len(seen), 1)
        self.assertFalse(db.in_transaction)
        self.assertEqual(result['candidate_bundle'], {'synthetic_callback_completed': True})
        self.assertEqual(result['summary']['window_rows'], 2)
        self.assertEqual(result['summary']['owner_rows'], 1)
        normal = source.read_window(db, '10', '1', end=605000, old_end=1050)
        self.assertNotIn('candidate_bundle', normal)
        self.assertEqual(normal['qualification_state'], 'not_run')

    def test_unconfirmed_primary_key_prevents_r4_callback(self):
        for primary, kind in [('PRIMARY KEY ([40001],[40003])', 'INTEGER'),
                              ('PRIMARY KEY ([40001])', 'TEXT')]:
            with self.subTest(primary=primary, kind=kind):
                db = self.fixture(primary, kind)
                calls = []
                with self.assertRaisesRegex(Exception, '^(SCHEMA_UNCONFIRMED|TIME_SCHEMA_UNCONFIRMED)$'):
                    source.read_window(db, '10', '1', end=605000, old_end=1050,
                                       candidate_builder=lambda *a, **k: calls.append(True))
                self.assertEqual(calls, [])
                self.assertFalse(db.in_transaction)

    def test_callback_failure_rolls_back_without_returning_an_empty_success(self):
        db = self.fixture()
        def broken(*args, **kwargs):
            raise ValueError('SYNTHETIC_FAILURE')
        with self.assertRaises(ValueError):
            source.read_window(db, '10', '1', end=605000, old_end=1050, candidate_builder=broken)
        self.assertFalse(db.in_transaction)

    def test_schema_refusals_are_fixed_and_precede_any_data_selection(self):
        for primary, kind in [('UNIQUE ([40001])', 'INTEGER'),
                              ('PRIMARY KEY ([40003],[40001])', 'INTEGER'),
                              ('PRIMARY KEY ([40001])', 'INT'),
                              ('PRIMARY KEY ([40001])', 'TEXT')]:
            with self.subTest(primary=primary, kind=kind):
                db = self.fixture(primary, kind)
                with patch.object(source, '_select_rows') as select:
                    with self.assertRaisesRegex(source.OnlineError, '^SCHEMA_UNCONFIRMED$'):
                        source.read_window(db, '10', '1', end=605000, old_end=1050,
                                           candidate_builder=lambda *a, **k: {})
                    select.assert_not_called()
                self.assertFalse(db.in_transaction)

    def test_default_path_does_not_gain_schema_restriction(self):
        db = self.fixture('UNIQUE ([40001])')
        result = source.read_window(db, '10', '1', end=605000, old_end=1050)
        self.assertEqual(result['summary']['window_rows'], 2)
        self.assertNotIn('candidate_bundle', result)

    def test_summary_failure_prevents_callback(self):
        db = self.fixture()
        with patch.object(source, 'safe_summary', side_effect=ValueError('PREVIEW_INPUT_INVALID')):
            calls = []
            with self.assertRaisesRegex(ValueError, '^PREVIEW_INPUT_INVALID$'):
                source.read_window(db, '10', '1', end=605000, old_end=1050,
                                   candidate_builder=lambda *a, **k: calls.append(True))
            self.assertEqual(calls, [])
        self.assertFalse(db.in_transaction)

    def test_falsy_callable_still_enables_callback(self):
        db = self.fixture(id_type='integer')
        class Builder:
            def __bool__(self): return False
            def __call__(self, rows, **kwargs): return {'rows': len(rows)}
        result = source.read_window(db, '10', '1', end=605000, old_end=1050,
                                   candidate_builder=Builder())
        self.assertEqual(result['candidate_bundle'], {'rows': 2})

    def test_source_rows_keep_missing_reference_column_explicit(self):
        db = self.fixture()
        rows = source._select_rows(db, '10', 0, 2000)
        self.assertEqual([len(row) for row in rows], [14, 14])
        self.assertEqual([row[13] for row in rows], [None, None])
        self.assertEqual([row[2] for row in rows], [b'u2', b'u1'])

    def test_source_rows_carry_only_actual_integer_reference_ids(self):
        db = self.fixture()
        db.execute('ALTER TABLE group_msg_table ADD COLUMN [40006]')
        signed_id = -(2**63) + 17
        db.execute('UPDATE group_msg_table SET [40006]=? WHERE [40001]=1', (signed_id,))
        db.execute('UPDATE group_msg_table SET [40006]=? WHERE [40001]=2', ('991',))
        received = []
        def build(rows, **kwargs):
            self.assertTrue(db.in_transaction)
            self.assertEqual([len(row) for row in rows], [14, 14])
            received.extend((row[0], row[2], row[13]) for row in rows)
            return {}
        source.read_window(db, '10', '1', end=605000, old_end=1050, candidate_builder=build)
        self.assertEqual(received, [(1, b'u2', signed_id), (2, b'u1', None)])


if __name__ == '__main__':
    unittest.main()
