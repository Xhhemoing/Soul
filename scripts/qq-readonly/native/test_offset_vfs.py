"""Synthetic SQLCipher VFS regression; no QQ client, data, or credentials.

Run using the existing pysqlcipher3 Python runtime. SOULQQ_VFS_DLL names the
production DLL. SOULQQ_VFS_ZERO_DLL names a second DLL compiled with
/DSOULQQ_TEST_OFFSET_ZERO=1, used only for native WAL/shm concurrency fixtures.
SOULQQ_VFS_WRITER_DLL names the isolated /DSOULQQ_TEST_WRITER=1 fixture DLL.
All databases and sidecars are confined to TemporaryDirectory instances.
"""
import os
from pathlib import Path
import json
import subprocess
import sys
import threading
import tempfile
import unittest

from pysqlcipher3 import dbapi2 as cipher


KEY = "SyntheticOffsetKeyOnly"


def apply_key(connection, key=KEY):
    connection.execute("PRAGMA key = '%s'" % key)
    connection.execute('PRAGMA cipher_page_size=4096')
    connection.execute('PRAGMA kdf_iter=4000')
    connection.execute('PRAGMA cipher_hmac_algorithm=HMAC_SHA1')
    connection.execute('PRAGMA cipher_kdf_algorithm=PBKDF2_HMAC_SHA512')


def connect_reader(path, name='soulqq_offset', mode='ro'):
    connection = cipher.connect(path.as_uri() + '?mode=' + mode
                                + '&readonly_shm=1&vfs=' + name, uri=True,
                                isolation_level=None)
    connection.execute('PRAGMA busy_timeout=100')
    connection.execute('PRAGMA mmap_size=0')
    return connection


class OffsetVfsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Keep the loader alive: VFS callback pointers must outlive connections.
        cls.loader = cipher.connect(':memory:')
        cls.loader.enable_load_extension(True)
        cls.loader.load_extension(str(Path(os.environ['SOULQQ_VFS_DLL']).resolve()))
        cls.loader.load_extension(str(Path(os.environ['SOULQQ_VFS_ZERO_DLL']).resolve()))
        cls.loader.enable_load_extension(False)

    @classmethod
    def tearDownClass(cls):
        cls.loader.close()

    def fixture(self, wrapped=True):
        temporary = tempfile.TemporaryDirectory(prefix='soulqq-vfs-synthetic-')
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        path = root / 'source.db'
        writer = cipher.connect(str(path))
        apply_key(writer)
        writer.execute('CREATE TABLE synthetic_rows (id INTEGER PRIMARY KEY, body BLOB)')
        writer.execute('INSERT INTO synthetic_rows VALUES (1, ?)', (b'\x00\xffsynthetic',))
        writer.commit()
        writer.close()
        if wrapped:
            # Only an offline synthetic fixture is copied/wrapped, never QQ.
            path.write_bytes(b'Q' * 1024 + path.read_bytes())
        return root, path

    def test_wrapped_encrypted_database_reads_exact_bytes(self):
        _, path = self.fixture()
        reader = connect_reader(path)
        try:
            apply_key(reader)
            self.assertEqual(reader.execute('SELECT id, body FROM synthetic_rows').fetchall(),
                             [(1, b'\x00\xffsynthetic')])
        finally:
            reader.close()

    def test_wrong_key_is_rejected(self):
        _, path = self.fixture()
        reader = connect_reader(path)
        self.addCleanup(reader.close)
        apply_key(reader, 'WrongSyntheticKey')
        with self.assertRaises(cipher.DatabaseError):
            reader.execute('SELECT * FROM synthetic_rows').fetchall()

    def test_readwrite_and_create_open_are_rejected(self):
        _, path = self.fixture()
        for mode in ('rw', 'rwc'):
            with self.subTest(mode=mode), self.assertRaises(cipher.DatabaseError):
                connect_reader(path, mode=mode).close()

    def test_readonly_writes_do_not_change_database_or_create_sidecars(self):
        root, path = self.fixture()
        before = path.read_bytes()
        reader = connect_reader(path)
        self.addCleanup(reader.close)
        apply_key(reader)
        self.assertEqual(reader.execute('SELECT count(*) FROM synthetic_rows').fetchone()[0], 1)
        with self.assertRaises(cipher.DatabaseError):
            reader.execute('INSERT INTO synthetic_rows VALUES (2, X\'01\')')
        reader.close()
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(sorted(item.name for item in root.iterdir()), ['source.db'])

    def test_mmap_request_cannot_bypass_offset_read(self):
        _, path = self.fixture()
        reader = connect_reader(path)
        self.addCleanup(reader.close)
        apply_key(reader)
        reader.execute('PRAGMA mmap_size=268435456')
        self.assertEqual(reader.execute('SELECT body FROM synthetic_rows').fetchone()[0],
                         b'\x00\xffsynthetic')

    def test_short_wrapper_is_rejected(self):
        root, _ = self.fixture()
        path = root / 'short.db'
        path.write_bytes(b'Q' * 512)
        with self.assertRaises(cipher.DatabaseError):
            reader = connect_reader(path)
            try:
                apply_key(reader)
                reader.execute('SELECT * FROM sqlite_master').fetchall()
            finally:
                reader.close()

    def test_layout_split_refuses_one_gibibyte_main_file(self):
        root, _ = self.fixture()
        path = root / 'layout-split.db'
        with path.open('wb') as output:
            if os.name == 'nt':
                # Make the bounded synthetic fixture sparse before extending.
                import ctypes
                from ctypes import wintypes
                import msvcrt
                control = ctypes.WinDLL('kernel32', use_last_error=True).DeviceIoControl
                control.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID,
                                    wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                    ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
                control.restype = wintypes.BOOL
                returned = wintypes.DWORD()
                self.assertTrue(control(msvcrt.get_osfhandle(output.fileno()), 0x900C4,
                                        None, 0, None, 0, ctypes.byref(returned), None),
                                'could not mark synthetic boundary fixture sparse')
            output.truncate(0x40000000)
        with self.assertRaises(cipher.DatabaseError):
            connect_reader(path).close()

    def test_shm_must_be_readonly_and_lock_bypass_is_rejected(self):
        _, path = self.fixture()
        for suffix in ('readonly_shm=0', 'readonly_shm=1&immutable=1',
                       'readonly_shm=1&nolock=1'):
            with self.subTest(suffix=suffix), self.assertRaises(cipher.DatabaseError):
                cipher.connect(path.as_uri() + '?mode=ro&vfs=soulqq_offset&' + suffix,
                               uri=True).close()

    def test_wal_commit_and_snapshot_preserve_concurrent_writer(self):
        _, path = self.fixture(wrapped=False)
        writer = cipher.connect(str(path))
        self.addCleanup(writer.close)
        apply_key(writer)
        self.assertEqual(writer.execute('PRAGMA journal_mode=WAL').fetchone()[0], 'wal')
        writer.execute('PRAGMA wal_autocheckpoint=0')
        writer.execute('INSERT INTO synthetic_rows VALUES (2, ?)', (b'wal-only',))
        writer.commit()
        self.assertTrue(Path(str(path) + '-wal').is_file())
        reader = connect_reader(path, name='soulqq_offset_test_zero')
        self.addCleanup(reader.close)
        apply_key(reader)
        reader.execute('BEGIN')
        self.assertEqual(reader.execute('SELECT count(*) FROM synthetic_rows').fetchone()[0], 2)
        failures = []
        finished = threading.Event()

        def concurrent_writer():
            try:
                other = cipher.connect(str(path), timeout=0.1)
                try:
                    apply_key(other)
                    other.execute('PRAGMA wal_autocheckpoint=0')
                    for ident in range(3, 23):
                        other.execute('INSERT INTO synthetic_rows VALUES (?, ?)', (ident, b'new'))
                        other.commit()
                finally:
                    other.close()
            except Exception as error:
                failures.append(type(error).__name__)
            finally:
                finished.set()

        worker = threading.Thread(target=concurrent_writer)
        worker.start()
        self.assertTrue(finished.wait(10), 'synthetic writer did not finish')
        worker.join(1)
        self.assertEqual(failures, [])
        self.assertEqual(reader.execute('SELECT count(*) FROM synthetic_rows').fetchone()[0], 2)
        reader.execute('COMMIT')
        self.assertEqual(reader.execute('SELECT count(*) FROM synthetic_rows').fetchone()[0], 22)
        reader.close()

    def test_separate_process_uses_readonly_shm_with_committed_snapshot(self):
        _, path = self.fixture(wrapped=False)
        writer = cipher.connect(str(path))
        self.addCleanup(writer.close)
        apply_key(writer)
        self.assertEqual(writer.execute('PRAGMA journal_mode=WAL').fetchone()[0], 'wal')
        writer.execute('PRAGMA wal_autocheckpoint=0')
        writer.execute('INSERT INTO synthetic_rows VALUES (2, ?)', (b'wal-only',))
        writer.commit()
        unchanged = {suffix: Path(str(path) + suffix).read_bytes()
                     for suffix in ('', '-wal', '-shm')}
        child = subprocess.Popen([sys.executable, '-B', str(Path(__file__).resolve()),
                                  '--synthetic-wal-reader', str(path)],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True, encoding='utf-8')

        def stop_child():
            if child.poll() is None:
                child.kill()
            child.communicate(timeout=5)

        self.addCleanup(stop_child)
        started = threading.Event()
        first_line = []

        def read_ready():
            first_line.append(child.stdout.readline())
            started.set()

        handshake = threading.Thread(target=read_ready, daemon=True)
        handshake.start()
        self.assertTrue(started.wait(10), 'separate synthetic reader did not become ready')
        handshake.join(1)
        self.assertEqual(first_line, ['SNAPSHOT_READY_2\n'])
        for suffix, before in unchanged.items():
            self.assertEqual(Path(str(path) + suffix).read_bytes(), before,
                             'reader changed a synthetic source/sidecar')
        # The writer commits while another process owns the old read snapshot.
        for ident in range(3, 23):
            writer.execute('INSERT INTO synthetic_rows VALUES (?, ?)', (ident, b'new'))
            writer.commit()
        output, error = child.communicate('continue\n', timeout=10)
        self.assertEqual(child.returncode, 0, 'separate synthetic reader failed')
        self.assertEqual(error, '')
        self.assertEqual(json.loads(output), {'inside_snapshot': 2, 'after_commit': 22})

    def test_production_offset_reads_unshifted_wal_from_wrapped_live_writer(self):
        # This specifically catches applying the MAIN_DB +1024 offset to WAL.
        # The writer capability exists only in the third synthetic-build DLL.
        self.loader.enable_load_extension(True)
        try:
            self.loader.load_extension(str(Path(os.environ['SOULQQ_VFS_WRITER_DLL']).resolve()))
        finally:
            self.loader.enable_load_extension(False)
        _, path = self.fixture()
        writer = cipher.connect(path.as_uri() + '?mode=rw&vfs=soulqq_offset_test_writer',
                                uri=True, isolation_level=None)
        self.addCleanup(writer.close)
        apply_key(writer)
        self.assertEqual(writer.execute('PRAGMA journal_mode=WAL').fetchone()[0], 'wal')
        writer.execute('PRAGMA wal_autocheckpoint=0')
        before_main = path.read_bytes()
        writer.execute('INSERT INTO synthetic_rows VALUES (2, ?)', (b'production-wal-only',))
        # Page data exists in WAL only; MAIN_DB still has the QQ wrapper.
        self.assertEqual(path.read_bytes()[1024:], before_main[1024:])
        self.assertEqual(path.read_bytes()[:1024], b'Q' * 1024)
        self.assertIn(Path(str(path) + '-wal').read_bytes()[:4],
                      (b'\x37\x7f\x06\x82', b'\x37\x7f\x06\x83'))
        reader = connect_reader(path)
        self.addCleanup(reader.close)
        apply_key(reader)
        reader.execute('BEGIN')
        self.assertEqual(reader.execute('SELECT body FROM synthetic_rows WHERE id=2').fetchone(),
                         (b'production-wal-only',))
        for ident in range(3, 23):
            writer.execute('INSERT INTO synthetic_rows VALUES (?, ?)', (ident, b'new'))
        self.assertEqual(reader.execute('SELECT count(*) FROM synthetic_rows').fetchone()[0], 2)
        reader.execute('COMMIT')
        self.assertEqual(reader.execute('SELECT count(*) FROM synthetic_rows').fetchone()[0], 22)
        reader.close()


def synthetic_wal_reader(path):
    """Child has no writer connection, so Windows cannot reuse a RW shm node."""
    loader = cipher.connect(':memory:')
    loader.enable_load_extension(True)
    loader.load_extension(str(Path(os.environ['SOULQQ_VFS_ZERO_DLL']).resolve()))
    loader.enable_load_extension(False)
    reader = connect_reader(Path(path), name='soulqq_offset_test_zero')
    try:
        apply_key(reader)
        reader.execute('BEGIN')
        if reader.execute('SELECT count(*) FROM synthetic_rows').fetchone()[0] != 2:
            raise RuntimeError('SYNTHETIC_INITIAL_SNAPSHOT_MISMATCH')
        print('SNAPSHOT_READY_2', flush=True)
        if sys.stdin.readline() != 'continue\n':
            raise RuntimeError('SYNTHETIC_HANDSHAKE_FAILED')
        inside = reader.execute('SELECT count(*) FROM synthetic_rows').fetchone()[0]
        reader.execute('COMMIT')
        after = reader.execute('SELECT count(*) FROM synthetic_rows').fetchone()[0]
        print(json.dumps({'inside_snapshot': inside, 'after_commit': after}), flush=True)
    finally:
        reader.close()
        loader.close()


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--synthetic-wal-reader':
        synthetic_wal_reader(sys.argv[2])
    else:
        unittest.main()
