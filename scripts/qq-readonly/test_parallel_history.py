"""Generated SQLite fixtures and temporary Windows lease files only."""
import contextlib
import os
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

try:
    import parallel_history as parallel
except ModuleNotFoundError as error:
    if error.name != 'parallel_history':
        raise
    parallel = None


class ParallelHistoryTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(parallel, 'parallel_history implementation is missing')
        self.temp = tempfile.TemporaryDirectory(prefix='synthetic-parallel-history-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root/'archive').mkdir()
        (self.root/'live').mkdir()
        self.path = self.root/'archive'/'nt_msg.db'
        self.live = self.root/'live'/'nt_msg.db'
        self.live.write_bytes(b'synthetic live file; must not be leased')
        self.owned = SimpleNamespace(scope={'work_dir':str(self.path.parent),'end_epoch_seconds':700000},
                                     source_dir=self.live.parent, api=sqlite3, _key='synthetic')

    def fixture(self, declaration='[40001] INTEGER PRIMARY KEY'):
        db = sqlite3.connect(self.path)
        db.execute(f'CREATE TABLE group_msg_table ({declaration},[40003],[40020],[40021],[40027],[40030],[40033],[40050],[40800])')
        values = [-9223372036854775808,-100,-1,0,1,100,9223372036854775807]
        for value in values:
            db.execute('INSERT INTO group_msg_table VALUES (?,?,?,?,?,?,?,?,?)',
                       (value,value,'synthetic-uid','10',7,10,2,699999,None))
        db.execute('INSERT INTO group_msg_table VALUES (2,2,\'uid\',\'99\',9,99,2,699999,NULL)')
        db.execute('INSERT INTO group_msg_table VALUES (3,3,\'uid\',\'10\',7,10,2,1,NULL)')
        db.execute('INSERT INTO group_msg_table VALUES (4,4,\'uid\',\'10\',7,10,2,699999,x\'01\')')
        db.commit()
        db.close()
        return set(values)

    @contextlib.contextmanager
    def connection(self):
        db = sqlite3.connect(self.path.as_uri()+'?mode=ro&immutable=1', uri=True)
        try:
            yield db
        finally:
            db.close()

    def test_complementary_ranges_cover_negative_positive_and_extreme_rowids(self):
        expected = self.fixture()
        result, stats = parallel._collect(self.connection, '10', 700000, priority=contextlib.nullcontext)
        self.assertEqual(set(result), expected)
        self.assertEqual(stats['workers'], 2)
        self.assertEqual(stats['rows'], 7)
        self.assertEqual(sum(stats['worker_rows']), 7)
        self.assertEqual(set(stats), {'workers','elapsed_ms','rows','worker_rows','worker_ms'})
        self.assertNotIn('synthetic-uid', repr(stats))

    def test_rank_split_keeps_all_scope_filters(self):
        for side in (0, 1):
            sql, params = parallel._query('10',700000,side)
            self.assertIn('[40021] IN (?,?)', sql)
            self.assertIn('[40050]>=?', sql)
            self.assertIn('[40050]<=?', sql)
            self.assertIn('[40800] IS NULL', sql)
            self.assertEqual(params, ('10',10,95200,700000))

    def test_rank_boundary_balances_sparse_rowids_and_preserves_empty_odd_even_sets(self):
        cases=([],[0],[-9,9000000],[-100,-99,-98,-97,-96,9000000],
               [-9223372036854775808,-101,-100,-99,-98,-97,9223372036854775807])
        for values in cases:
            with self.subTest(size=len(values)):
                db=sqlite3.connect(':memory:')
                try:
                    db.execute('CREATE TABLE group_msg_table ([40001] INTEGER PRIMARY KEY,[40003],[40020],[40021],[40027],[40030],[40033],[40050],[40800])')
                    for value in values:
                        db.execute('INSERT INTO group_msg_table VALUES (?,?,?,?,?,?,?,?,?)',
                                   (value,value,'uid','10',7,10,2,699999,None))
                    parts=[]
                    for side in (0,1):
                        sql,params=parallel._query('10',700000,side)
                        parts.append({row[0] for row in db.execute(sql,params)})
                    self.assertEqual(parts[0]&parts[1],set())
                    self.assertEqual(parts[0]|parts[1],set(values))
                    self.assertEqual(len(parts[0]),(len(values)+1)//2)
                    self.assertEqual(len(parts[1]),len(values)//2)
                finally:
                    db.close()

    def test_rank_query_uses_rowid_order_without_temporary_sort(self):
        self.fixture()
        with self.connection() as db:
            for side in (0,1):
                sql,params=parallel._query('10',700000,side)
                details=' '.join(row[3].upper() for row in db.execute('EXPLAIN QUERY PLAN '+sql,params))
                self.assertIn('USING INTEGER PRIMARY KEY',details)
                self.assertNotIn('TEMP B-TREE',details)

    def test_covering_rank_matches_full_identity_map_and_keeps_pivot_inside_sql(self):
        expected=self.fixture()
        db=sqlite3.connect(self.path)
        db.execute('CREATE INDEX "synthetic narrow "" quoted" ON group_msg_table ([40027],[40003])')
        db.commit();db.close()
        legacy,_=parallel._collect(self.connection,'10',700000,priority=contextlib.nullcontext)
        result,stats=parallel._collect(self.connection,'10',700000,priority=contextlib.nullcontext,strategy='covering_rank')
        self.assertEqual(set(result),expected)
        self.assertEqual(result,legacy)
        self.assertEqual(sum(stats['worker_rows']),7)
        with patch.object(parallel,'MAX_SORT_ROWS',3),self.assertRaises(parallel.Unsupported) as caught:
            parallel._collect(self.connection,'10',700000,priority=contextlib.nullcontext,strategy='covering_rank')
        self.assertEqual(caught.exception.code,'SORT_LIMIT_EXCEEDED')
        with self.connection() as db:
            index=parallel._covering_index(db)
            sql,params=parallel._query('10',700000,0,covering_index=index)
            details=' '.join(row[3].upper() for row in db.execute('EXPLAIN QUERY PLAN '+sql,params))
            self.assertEqual(details.count('USING COVERING INDEX'),2)
            self.assertIn('TEMP B-TREE',details)
            self.assertIn('[40800] IS NULL',sql)
            self.assertIn('LIMIT 100001',sql)

    def test_covering_rank_rejects_partial_expression_and_other_index_layouts(self):
        for definition in ('([40027],[40003]) WHERE [40027]=7',
                           '([40027],lower([40003]))',
                           '([40027],[40003],[40020])',
                           '([40027] DESC,[40003])'):
            with self.subTest(definition=definition):
                db=sqlite3.connect(':memory:')
                try:
                    db.execute('CREATE TABLE group_msg_table ([40001] INTEGER PRIMARY KEY,[40027],[40003],[40020])')
                    db.execute('CREATE INDEX synthetic_bad ON group_msg_table '+definition)
                    with self.assertRaises(parallel.Unsupported):parallel._covering_index(db)
                finally:db.close()

    def test_covering_rank_refuses_without_suitable_index_and_unknown_strategy(self):
        self.fixture()
        for strategy in ('covering_rank','unknown'):
            with self.subTest(strategy=strategy),self.assertRaises(parallel.Unsupported):
                parallel._collect(self.connection,'10',700000,priority=contextlib.nullcontext,strategy=strategy)

    def test_nonalias_desc_and_without_rowid_schemas_are_rejected(self):
        for declaration, suffix in (('[40001] INTEGER PRIMARY KEY DESC',''),
                                     ('[40001] INTEGER PRIMARY KEY',' WITHOUT ROWID'),
                                     ('[40001] INT PRIMARY KEY','')):
            with self.subTest(declaration=declaration,suffix=suffix):
                db=sqlite3.connect(':memory:')
                try:
                    db.execute(f'CREATE TABLE group_msg_table ({declaration},[40003],[40020],[40021],[40027],[40030],[40033],[40050],[40800]){suffix}')
                    with self.assertRaises(parallel.Unsupported):
                        parallel._check_schema(db)
                finally:
                    db.close()

    def test_merge_rejects_duplicate_ids_and_global_budgets(self):
        self.fixture()
        with patch.object(parallel, 'MAX_ROWS', 2):
            with self.assertRaises(parallel.Unsupported):
                parallel._collect(self.connection,'10',700000,priority=contextlib.nullcontext)
        with patch.object(parallel, 'MAX_UID_BYTES', 1):
            with self.assertRaises(parallel.Unsupported):
                parallel._collect(self.connection,'10',700000,priority=contextlib.nullcontext)
        with self.assertRaises(parallel.Unsupported):
            parallel._merge([{1:None},{1:None}])

    def test_oversize_uid_is_not_materialized_before_global_byte_budget(self):
        self.fixture()
        db=sqlite3.connect(self.path)
        db.execute('UPDATE group_msg_table SET [40020]=? WHERE [40001]=0',('x'*65537,))
        db.commit();db.close()
        with self.connection() as db:
            sql,params=parallel._query('10',700000,0)
            row=next(row for row in db.execute(sql,params) if row[0]==0)
            self.assertTrue(row[2] is None,'oversize UID must remain unmaterialized')
            self.assertEqual(row[8],65537)
        with self.assertRaises(parallel.Unsupported) as caught:
            parallel._collect(self.connection,'10',700000,priority=contextlib.nullcontext)
        self.assertEqual(caught.exception.code,'LIMIT_EXCEEDED')

    @unittest.skipUnless(os.name=='nt','Windows CreateFile sharing is required')
    def test_real_read_lease_rejects_existing_and_new_writers_and_replacement(self):
        self.fixture()
        with self.path.open('r+b'):
            with self.assertRaises(parallel.Unsupported):
                with parallel._archive_lease(self.path,self.live,self.root):
                    pass
        with parallel._archive_lease(self.path,self.live,self.root):
            with self.assertRaises(OSError):
                with self.path.open('r+b'):
                    pass
            replacement=self.root/'replacement'
            replacement.write_bytes(b'synthetic replacement')
            with self.assertRaises(OSError):
                os.replace(replacement,self.path)
        with self.path.open('r+b'):
            pass

    @unittest.skipUnless(os.name=='nt','Windows file identity is required')
    def test_live_path_and_hardlink_are_rejected_before_parallel_reads(self):
        self.fixture()
        with self.assertRaises(parallel.Unsupported):
            with parallel._archive_lease(self.live,self.live,self.root):
                pass
        linked=self.root/'linked.db'
        os.link(self.live,linked)
        opened=[]
        original_file=parallel._file
        @contextlib.contextmanager
        def watch(path,**options):
            opened.append(options.get('access',0x80000000))
            with original_file(path,**options) as handle:
                yield handle
        with patch.object(parallel,'_file',watch),self.assertRaises(parallel.Unsupported):
            with parallel._archive_lease(linked,self.live,self.root):pass
        self.assertNotIn(0x80000000,opened,'live alias must be rejected before restrictive READ lease')

    @unittest.skipUnless(os.name=='nt','Windows file identity is required')
    def test_archive_replacement_between_attribute_check_and_lease_is_rejected(self):
        self.fixture()
        replacement=self.root/'replacement'
        replacement.write_bytes(b'synthetic replacement with a different file ID')
        original_file=parallel._file
        swapped=False
        @contextlib.contextmanager
        def replace_before_lease(path,**options):
            nonlocal swapped
            if not swapped and options.get('access',0x80000000)==0x80000000:
                swapped=True
                os.replace(replacement,self.path)
            with original_file(path,**options) as handle:yield handle
        with patch.object(parallel,'_file',replace_before_lease),self.assertRaises(parallel.Unsupported) as caught:
            with parallel._archive_lease(self.path,self.live,self.root):pass
        self.assertEqual(caught.exception.code,'PATH_UNSUPPORTED')

    @unittest.skipUnless(os.name=='nt','Windows hardlink/lease semantics are required')
    def test_archive_wal_alias_of_live_wal_is_rejected_before_restrictive_handle(self):
        self.fixture()
        live_wal=Path(str(self.live)+'-wal')
        live_wal.write_bytes(b'')
        archive_wal=Path(str(self.path)+'-wal')
        os.link(live_wal,archive_wal)
        opened=[];original_file=parallel._file
        @contextlib.contextmanager
        def watch(path,**options):
            opened.append((Path(path),options.get('access',0x80000000)))
            with original_file(path,**options) as handle:yield handle
        with patch.object(parallel,'_file',watch),self.assertRaises(parallel.Unsupported) as caught:
            with parallel._archive_lease(self.path,self.live,self.root):pass
        self.assertEqual(caught.exception.code,'PATH_UNSUPPORTED')
        self.assertNotIn((archive_wal,0x80000000),opened)
        with live_wal.open('r+b'):
            pass

    @unittest.skipUnless(os.name=='nt','Windows hardlink/lease semantics are required')
    def test_archive_main_alias_of_live_wal_is_rejected_without_restrictive_handle(self):
        live_wal=Path(str(self.live)+'-wal')
        live_wal.write_bytes(b'')
        os.link(live_wal,self.path)
        opened=[];original_file=parallel._file
        @contextlib.contextmanager
        def watch(path,**options):
            opened.append((Path(path),options.get('access',0x80000000)))
            with original_file(path,**options) as handle:yield handle
        with patch.object(parallel,'_file',watch),self.assertRaises(parallel.Unsupported) as caught:
            with parallel._archive_lease(self.path,self.live,self.root):pass
        self.assertEqual(caught.exception.code,'PATH_UNSUPPORTED')
        self.assertNotIn((self.path,0x80000000),opened)
        with live_wal.open('r+b'):
            pass

    @unittest.skipUnless(os.name=='nt','Windows file lease is required')
    def test_empty_wal_and_existing_shm_are_safe_but_nonempty_wal_and_journal_refuse(self):
        self.fixture()
        wal=Path(str(self.path)+'-wal');shm=Path(str(self.path)+'-shm')
        wal.write_bytes(b'');shm.write_bytes(b'synthetic ignored SHM')
        with parallel._archive_lease(self.path,self.live,self.root):
            with self.assertRaises(OSError):
                with wal.open('r+b'):
                    pass
        wal.write_bytes(b'nonempty WAL')
        with self.assertRaises(parallel.Unsupported):
            with parallel._archive_lease(self.path,self.live,self.root):
                pass
        wal.write_bytes(b'')
        Path(str(self.path)+'-journal').write_bytes(b'')
        with self.assertRaises(parallel.Unsupported):
            with parallel._archive_lease(self.path,self.live,self.root):
                pass

    @unittest.skipUnless(os.name=='nt','Windows lease/priority are required')
    def test_public_read_opens_each_connection_in_own_thread_and_closes_on_failure(self):
        self.fixture()
        opened=[];closed=[]
        import threading
        @contextlib.contextmanager
        def fake_open(owned,path):
            db=sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)
            opened.append(threading.get_ident())
            try:yield db
            finally:db.close();closed.append(threading.get_ident())
        with patch.object(parallel,'ARCHIVE_ROOT',self.root),patch.object(parallel,'_open_connection',fake_open):
            result,stats=parallel.read(self.owned,'10')
        self.assertEqual(len(result),7)
        self.assertEqual(len(opened),3)
        self.assertEqual(sorted(opened),sorted(closed))
        self.assertEqual(len(set(opened)),3)
        self.assertEqual(stats['workers'],2)
        # Failure still waits for both workers and closes every opened handle.
        opened.clear();closed.clear()
        with patch.object(parallel,'ARCHIVE_ROOT',self.root),patch.object(parallel,'_open_connection',fake_open),patch.object(parallel,'MAX_ROWS',1):
            with self.assertRaises(parallel.Unsupported):
                parallel.read(self.owned,'10')
        self.assertEqual(sorted(opened),sorted(closed))
        with self.path.open('r+b'):
            pass


if __name__=='__main__':
    unittest.main()
