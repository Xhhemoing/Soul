"""Dispatch/failure regressions; entirely synthetic or mocked local sources."""
import contextlib
from pathlib import Path
import tempfile
import types
import unittest
import sqlite3
from unittest.mock import patch

import online_source as source
import parallel_history as parallel
import archive_history as archive
import test_online_cipher as cipher_fixture


class ArchiveHistoryTests(unittest.TestCase):
    def fixture(self):
        directory=tempfile.TemporaryDirectory();self.addCleanup(directory.cleanup)
        root=Path(directory.name)
        owned=types.SimpleNamespace(scope={'work_dir':str(root/'old'),'end_epoch_seconds':800000},
            _key='SYNTHETIC_KEY',api=object())
        return owned,root

    def test_success_uses_covering_map_without_serial_scan(self):
        owned,root=self.fixture();mapping={1:None}
        with patch.object(archive.source.legacy.reader,'inside',side_effect=lambda path,_:path),\
             patch.object(parallel,'ARCHIVE_ROOT',root),\
             patch.object(parallel,'read',return_value=(mapping,{'elapsed_ms':5.0})) as fast,\
             patch.object(archive,'_serial') as serial:
            self.assertIs(archive.read(owned,'10'),mapping)
        fast.assert_called_once_with(owned,'10',strategy='covering_rank');serial.assert_not_called()
        self.assertEqual(owned.history_read_stats['mode'],'covering_rank')

    def test_expected_capability_rejection_falls_back_to_complete_serial_query(self):
        for code in archive.FALLBACK_REASONS:
            with self.subTest(code=code):
                owned,root=self.fixture();mapping={1:None,2:None}
                with patch.object(archive.source.legacy.reader,'inside',side_effect=lambda path,_:path),\
                     patch.object(parallel,'ARCHIVE_ROOT',root),\
                     patch.object(parallel,'read',side_effect=parallel.Unsupported(code)),\
                     patch.object(archive,'_serial',return_value=mapping) as serial:
                    self.assertIs(archive.read(owned,'10'),mapping)
                serial.assert_called_once()
                self.assertEqual(owned.history_read_stats['fallback_reason'],code)

    def test_read_identity_and_payload_limits_never_fall_back(self):
        for code in ('READ_FAILED','IDENTITY_CONFLICT','LIMIT_EXCEEDED','LIVE_SOURCE','PATH_UNSUPPORTED'):
            owned,root=self.fixture()
            with patch.object(archive.source.legacy.reader,'inside',side_effect=lambda path,_:path),\
                 patch.object(parallel,'ARCHIVE_ROOT',root),\
                 patch.object(parallel,'read',side_effect=parallel.Unsupported(code)),\
                 patch.object(archive,'_serial') as serial:
                with self.assertRaisesRegex(source.OnlineError,'^ARCHIVE_READ_FAILED$'):
                    archive.read(owned,'10')
                serial.assert_not_called()

    def test_schema_query_io_failure_is_not_a_capability_fallback(self):
        class BrokenDb:
            def execute(self,*_):raise sqlite3.DatabaseError('SYNTHETIC malformed database')
        owned,root=self.fixture()
        def failed_read(*_,**__):parallel._check_schema(BrokenDb())
        with patch.object(archive.source.legacy.reader,'inside',side_effect=lambda path,_:path),\
             patch.object(parallel,'ARCHIVE_ROOT',root),\
             patch.object(parallel,'read',side_effect=failed_read),\
             patch.object(archive,'_serial') as serial:
            with self.assertRaisesRegex(source.OnlineError,'^ARCHIVE_READ_FAILED$'):
                archive.read(owned,'10')
            serial.assert_not_called()

    def test_unselected_archive_location_keeps_ordinary_readonly_serial(self):
        owned,root=self.fixture()
        with patch.object(archive.source.legacy.reader,'inside',side_effect=lambda path,_:path),\
             patch.object(parallel,'ARCHIVE_ROOT',root/'different'),\
             patch.object(parallel,'read') as fast,\
             patch.object(archive,'_serial',return_value={}) as serial:
            self.assertEqual(archive.read(owned,'10'),{})
        fast.assert_not_called();serial.assert_called_once()

    def test_serial_path_retains_original_predicate(self):
        owned,root=self.fixture();db=object()
        with patch.object(archive.source.legacy.reader,'open_readonly',return_value=contextlib.nullcontext()) as opened,\
             patch.object(archive.contextlib,'closing',return_value=contextlib.nullcontext(db)),\
             patch.object(archive.historical_query,'read',return_value={1:None}) as query:
            self.assertEqual(archive._serial(owned,root,'10'),{1:None})
        opened.assert_called_once_with(root/'nt_msg.db','SYNTHETIC_KEY',owned.api)
        query.assert_called_once_with(db,'10',800000,'legacy')

    def test_actual_sqlcipher_default_dispatch_uses_eligible_archive_index(self):
        helper=cipher_fixture.OnlineCipherTests('test_current_source_is_distinct_from_old_snapshot_and_matches_identity')
        self.addCleanup(helper.doCleanups)
        owned,_,_=helper.fixture(current_backfill=False)
        db=owned.api.connect(str(Path(owned.scope['work_dir'])/'nt_msg.db'),isolation_level=None)
        try:
            source.legacy.reader.apply_key(db,cipher_fixture.KEY)
            db.execute('CREATE INDEX synthetic_archive_ranges ON group_msg_table ([40027],[40003])')
        finally:db.close()
        result=owned.refresh()
        self.assertEqual(owned.history_read_stats['mode'],'covering_rank')
        self.assertEqual(result['historical_null_comparison']['original_null_rows'],1)
        self.assertEqual(result['historical_null_comparison']['online_still_null_rows'],1)


if __name__=='__main__':unittest.main()
