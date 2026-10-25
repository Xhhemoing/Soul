"""In-memory synthetic ordinary-table fixtures; no QQ files or FTS tokenizer."""
import sqlite3
import unittest
from unittest.mock import patch

try:
    import fts_projection as fts
except ModuleNotFoundError as error:
    if error.name != 'fts_projection':
        raise
    fts = None


EXPECTED = {'id': 101, 'seq': 202, 'peer': '303', 'sender_uid': 'synthetic-uid',
            'time': 505, 'partition': 303}
COLUMNS = ('40001', '40003', '40010', '40020', '40021', '40027', '40050', '41701', '41702')


def database(*, partition_type='INTEGER'):
    conn = sqlite3.connect(':memory:')
    conn.execute(f'''CREATE TABLE group_msg_fts (
        "40001" INTEGER, "40003" INTEGER, "40010" INTEGER, "40020" TEXT,
        "40021" TEXT, "40027" {partition_type}, "40050" INTEGER,
        "41701" TEXT, "41702" TEXT)''')
    return conn


def insert(conn, expected=None, text='FTS LOCAL PROJECTION', *, chat_type=2, filename='DO NOT USE'):
    expected = EXPECTED if expected is None else expected
    conn.execute('INSERT INTO group_msg_fts VALUES (?,?,?,?,?,?,?,?,?)', (
        expected['id'], expected['seq'], chat_type, expected['sender_uid'],
        expected['peer'], expected['partition'], expected['time'], text, filename))


class IterationOnly:
    def __init__(self, conn):
        self.conn = conn
        self.queries = []

    def execute(self, sql, parameters=()):
        self.queries.append((sql, parameters))
        cursor = self.conn.execute(sql, parameters)

        class Cursor:
            def __iter__(self):
                return iter(cursor)

            def fetchall(self):
                raise AssertionError('bulk fetch is forbidden')

        return Cursor()


class FtsProjectionTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(fts, 'fts_projection implementation is missing')
        self.conn = database()
        self.addCleanup(self.conn.close)

    def read(self, conn=None, expected=None):
        expected = EXPECTED if expected is None else expected
        return fts.read_fts_projections(self.conn if conn is None else conn, {expected['id']: expected})

    def test_exact_identity_is_labelled_projection_and_repr_omits_text(self):
        insert(self.conn)
        before = self.conn.total_changes
        mapping, counts = self.read()
        self.assertEqual(mapping[101].reason, 'matched_text_projection')
        self.assertEqual(mapping[101].text, 'FTS LOCAL PROJECTION')
        self.assertNotIn('FTS LOCAL PROJECTION', repr(mapping))
        self.assertEqual(counts['window_rows'], 1)
        self.assertEqual(counts['matched_text_projection_rows'], 1)
        self.assertEqual(self.conn.total_changes, before)

    def test_wrong_group_partition_or_chat_type_never_reads_other_scope_body(self):
        for change in ({'peer': 'another-group'}, {'partition': 999}):
            insert(self.conn, dict(EXPECTED, **change), text='OUTSIDE SCOPE')
        insert(self.conn, chat_type=1, text='PRIVATE CHAT')
        mapping, counts = self.read()
        self.assertEqual(mapping[101].reason, 'target_missing')
        self.assertIsNone(mapping[101].text)
        self.assertEqual(counts['target_missing_rows'], 1)

    def test_uid_seq_and_time_conflicts_are_identity_mismatch(self):
        for key, value in (('sender_uid', 'other'), ('seq', 999), ('time', 999)):
            with self.subTest(key=key):
                self.conn.execute('DELETE FROM group_msg_fts')
                insert(self.conn, dict(EXPECTED, **{key: value}))
                mapping, _ = self.read()
                self.assertEqual(mapping[101].reason, 'identity_mismatch')
                self.assertIsNone(mapping[101].text)

    def test_duplicate_id_is_rejected_even_identical_content(self):
        insert(self.conn)
        insert(self.conn)
        guard = IterationOnly(self.conn)
        mapping, _ = self.read(guard)
        self.assertEqual(mapping[101].reason, 'duplicate_id')
        self.assertIsNone(mapping[101].text)
        self.assertFalse(any('typeof("41701")' in sql for sql, _ in guard.queries))

    def test_missing_or_wrong_type_text_does_not_use_filename(self):
        for value, expected_reason in ((None, 'text_missing'), ('', 'text_empty'),
                                       (b'BLOB BODY', 'text_wrong_type'),
                                       ('x' * 65537, 'text_over_limit')):
            with self.subTest(reason=expected_reason):
                self.conn.execute('DELETE FROM group_msg_fts')
                insert(self.conn, text=value, filename='NEVER BODY')
                mapping, _ = self.read()
                self.assertEqual(mapping[101].reason, expected_reason)
                self.assertIsNone(mapping[101].text)

    def test_bad_utf8_sql_text_is_caught_without_python_text_factory_failure(self):
        insert(self.conn)
        self.conn.execute('UPDATE group_msg_fts SET "41701"=CAST(x\'ff534543524554\' AS TEXT)')
        mapping, _ = self.read()
        self.assertEqual(mapping[101].reason, 'text_bad_utf8')
        self.assertIsNone(mapping[101].text)

    def test_missing_identity_and_partition_type_drift_are_explicit(self):
        insert(self.conn, dict(EXPECTED, sender_uid=None))
        mapping, _ = self.read()
        self.assertEqual(mapping[101].reason, 'identity_missing')
        conn = database(partition_type='TEXT')
        self.addCleanup(conn.close)
        insert(conn)
        mapping, _ = self.read(conn)
        self.assertEqual(mapping[101].reason, 'identity_mismatch')

    def test_schema_missing_columns_view_and_virtual_table_are_unavailable(self):
        for sql in ('CREATE TABLE group_msg_fts ("40001" INTEGER)',
                    'CREATE VIEW group_msg_fts AS SELECT 1 AS "40001"'):
            conn = sqlite3.connect(':memory:')
            self.addCleanup(conn.close)
            conn.execute(sql)
            mapping, counts = self.read(conn)
            self.assertEqual(mapping[101].reason, 'schema_unavailable')
            self.assertEqual(counts['target_missing_rows'], 0)
        empty = sqlite3.connect(':memory:')
        self.addCleanup(empty.close)
        mapping, _ = self.read(empty)
        self.assertEqual(mapping[101].reason, 'schema_unavailable')

        class VirtualDeclaration:
            def execute(inner, sql, parameters=()):
                self.assertEqual(sql, 'SELECT type, sql FROM sqlite_master WHERE name = ?')
                return iter([('table', 'CREATE VIRTUAL TABLE group_msg_fts USING fts5(content)')])

        mapping, _ = self.read(VirtualDeclaration())
        self.assertEqual(mapping[101].reason, 'schema_unavailable')

    def test_query_failure_is_not_reported_as_missing_or_zero_denominator(self):
        insert(self.conn)

        class Failing:
            def execute(inner, sql, parameters=()):
                if 'FROM group_msg_fts' in sql:
                    raise sqlite3.OperationalError('synthetic PRIVATE BODY error')
                return self.conn.execute(sql, parameters)

        mapping, counts = self.read(Failing())
        self.assertEqual(mapping[101].reason, 'query_failed')
        self.assertNotIn('PRIVATE BODY', repr(mapping))
        self.assertEqual(counts['query_failed_rows'], 1)
        self.assertEqual(counts['target_missing_rows'], 0)

    def test_bounded_prepared_queries_and_no_tokenizer_filename_or_bulk_fetch(self):
        targets = {}
        for number in range(401):
            expected = dict(EXPECTED, id=1000 + number, seq=2000 + number)
            targets[expected['id']] = expected
            insert(self.conn, expected, text='LOCAL')
        unauthorized = dict(EXPECTED, id=99999, peer='another-group', partition=999)
        insert(self.conn, unauthorized, text='OUTSIDE')

        def authorize(action, first, second, database_name, trigger):
            if action == sqlite3.SQLITE_READ and (first == 'group_msg_fts_fts' or second == '41702'):
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        self.conn.set_authorizer(authorize)
        guard = IterationOnly(self.conn)
        mapping, counts = fts.read_fts_projections(guard, targets)
        self.assertEqual(counts['matched_text_projection_rows'], 401)
        self.assertNotIn(99999, mapping)
        selects = [(sql, params) for sql, params in guard.queries if 'FROM group_msg_fts' in sql]
        self.assertEqual(len(selects), 6)
        for sql, parameters in selects:
            self.assertIn('"40021" = ?', sql)
            self.assertIn('"40027" = ?', sql)
            self.assertIn('"40010" = 2', sql)
            self.assertIn('"40001" IN (', sql)
            self.assertLessEqual(len(parameters) - 3, 200)
            self.assertEqual(parameters[:2], ('303', 303))
            self.assertNotIn('MATCH', sql)

    def test_quoted_peer_parameter_is_not_sql_code(self):
        evil = dict(EXPECTED, peer="303' OR 1=1 --")
        insert(self.conn, text='OTHER SCOPE')
        mapping, _ = self.read(expected=evil)
        self.assertEqual(mapping[101].reason, 'target_missing')

    def test_duplicate_or_identity_change_between_metadata_and_body_is_rejected(self):
        insert(self.conn)

        class DuplicateRace:
            def execute(inner, sql, parameters=()):
                if 'typeof("41701")' in sql:
                    insert(self.conn, text='RACING DUPLICATE')
                return self.conn.execute(sql, parameters)

        mapping, _ = self.read(DuplicateRace())
        self.assertEqual(mapping[101].reason, 'duplicate_id')
        self.assertIsNone(mapping[101].text)
        self.conn.execute('DELETE FROM group_msg_fts')
        insert(self.conn)

        class IdentityRace:
            def execute(inner, sql, parameters=()):
                if 'typeof("41701")' in sql:
                    self.conn.execute('UPDATE group_msg_fts SET "40020"=?', ('changed-uid',))
                return self.conn.execute(sql, parameters)

        mapping, _ = self.read(IdentityRace())
        self.assertEqual(mapping[101].reason, 'identity_mismatch')
        self.assertIsNone(mapping[101].text)

    def test_text_limit_measures_utf8_bytes_rather_than_characters(self):
        for suffix, reason in (('a', 'matched_text_projection'), ('ab', 'text_over_limit')):
            self.conn.execute('DELETE FROM group_msg_fts')
            insert(self.conn, text='乙' * 21845 + suffix)
            mapping, _ = self.read()
            self.assertEqual(mapping[101].reason, reason)

    def test_read_byte_and_row_limits_discard_partial_success(self):
        targets = {number: dict(EXPECTED, id=number) for number in (101, 102)}
        for expected in targets.values():
            insert(self.conn, expected, text='x' * 100)
        with patch.object(fts, 'MAX_READ_BYTES', 150):
            mapping, counts = fts.read_fts_projections(IterationOnly(self.conn), targets)
            self.assertEqual(counts['read_limit_rows'], 2)
            self.assertTrue(all(item.text is None for item in mapping.values()))
        with patch.object(fts, 'MAX_READ_ROWS', 1):
            _, counts = fts.read_fts_projections(IterationOnly(self.conn), targets)
            self.assertEqual(counts['read_limit_rows'], 2)

    def test_summary_has_closed_synthetic_original_window_denominator(self):
        targets = {number: dict(EXPECTED, id=number, seq=number) for number in range(1408)}
        insert(self.conn, targets[0], text='ONE SYNTHETIC PROJECTION')
        mapping, counts = fts.read_fts_projections(self.conn, targets)
        self.assertEqual(len(mapping), 1408)
        self.assertEqual(counts['window_rows'], 1408)
        self.assertEqual(counts['matched_text_projection_rows'], 1)
        self.assertEqual(counts['target_missing_rows'], 1407)
        self.assertEqual(sum(value for key, value in counts.items() if key != 'window_rows'), 1408)

    def test_invalid_expected_is_not_filled_from_fts_and_empty_targets_do_not_query(self):
        insert(self.conn)
        invalid = dict(EXPECTED, sender_uid='')
        mapping, counts = fts.read_fts_projections(None, {101: invalid})
        self.assertEqual(mapping[101].reason, 'invalid_target')
        self.assertEqual(counts['invalid_target_rows'], 1)
        mapping, counts = fts.read_fts_projections(None, {})
        self.assertEqual(mapping, {})
        self.assertTrue(all(value == 0 for value in counts.values()))

    def test_primary_id_lookup_avoids_repeated_partition_scan(self):
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE group_msg_fts ("40001" INTEGER PRIMARY KEY,"40003" INTEGER,"40010" INTEGER,"40020" TEXT,"40021" TEXT,"40027" INTEGER,"40050" INTEGER,"41701" TEXT,"41702" TEXT)')
        db.execute('CREATE INDEX partition_lookup ON group_msg_fts ("40027")')
        guard=IterationOnly(db)
        targets={number:dict(EXPECTED,id=number) for number in range(1000,1200)}
        _,counts=fts.read_fts_projections(guard,targets)
        self.assertEqual(counts['target_missing_rows'],200)
        queries=[(sql,params) for sql,params in guard.queries if 'GROUP BY "40001"' in sql]
        self.assertEqual(len(queries),1)
        plan=' '.join(row[3] for row in db.execute('EXPLAIN QUERY PLAN '+queries[0][0],queries[0][1]))
        self.assertIn('INTEGER PRIMARY KEY',plan)
        self.assertNotIn('partition_lookup',plan)

    def test_unique_id_index_can_be_selected_without_changing_affinity(self):
        self.conn.execute('CREATE UNIQUE INDEX "id with space" ON group_msg_fts ("40001")')
        self.conn.execute('CREATE INDEX partition_lookup ON group_msg_fts ("40027")')
        guard=IterationOnly(self.conn)
        _,counts=fts.read_fts_projections(guard,{number:dict(EXPECTED,id=number) for number in range(1000,1200)})
        self.assertEqual(counts['target_missing_rows'],200)
        queries=[(sql,params) for sql,params in guard.queries if 'GROUP BY "40001"' in sql]
        self.assertIn('INDEXED BY "id with space"',queries[0][0])


if __name__ == '__main__':
    unittest.main()
