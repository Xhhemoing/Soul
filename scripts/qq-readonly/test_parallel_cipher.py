"""Actual SQLCipher on generated archives; never any QQ/source configuration."""
import unittest
from pathlib import Path
import test_online_cipher as cipher_fixture
import parallel_history


class ParallelCipherTests(unittest.TestCase):
    def fixture(self):
        helper=cipher_fixture.OnlineCipherTests('test_current_source_is_distinct_from_old_snapshot_and_matches_identity')
        self.addCleanup(helper.doCleanups)
        owned,_,_=helper.fixture(current_backfill=False)
        return owned,Path(owned.scope['work_dir'])/'nt_msg.db'

    def test_sqlcipher_parallel_mapping_matches_serial(self):
        owned,_=self.fixture()
        expected=owned.read_historical_nulls('10')
        actual,stats=parallel_history.read(owned,'10')
        self.assertEqual(actual,expected)
        self.assertEqual(stats['workers'],2)
        self.assertEqual(sum(stats['worker_rows']),len(expected))

    def test_empty_wal_and_existing_shm_are_ignored_without_changes(self):
        owned,path=self.fixture()
        expected=owned.read_historical_nulls('10')
        wal=Path(str(path)+'-wal');shm=Path(str(path)+'-shm')
        wal.write_bytes(b'');shm.write_bytes(b'synthetic unused shm'*100)
        before=(path.read_bytes(),wal.read_bytes(),shm.read_bytes())
        actual,_=parallel_history.read(owned,'10')
        self.assertEqual(actual,expected)
        self.assertEqual((path.read_bytes(),wal.read_bytes(),shm.read_bytes()),before)


if __name__=='__main__':unittest.main()
