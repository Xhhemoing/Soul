"""Real loopback verifier with synthetic bundles only."""
import contextlib
import io
import json
import threading
import unittest
from unittest.mock import patch

try:
    import preview_check as check
except ModuleNotFoundError as error:
    if error.name != 'preview_check':
        raise
    check = None


SECRET = 'SYNTHETIC BODY MUST STAY IN MEMORY'


class SyntheticOwned:
    def __init__(self, fail_second=False):
        self.calls = 0
        self.bundles = []
        self.row_lists = []
        self._last_bundle = None
        self.fail_second = fail_second

    def refresh(self):
        self.calls += 1
        print(SECRET)
        if self.fail_second and self.calls == 2:
            raise RuntimeError(SECRET)
        summary = {'kind':'online_acquisition', 'window_rows':self.calls,
                   'owner_rows':1, 'direct_text_rows':1, 'primary_body_missing_rows':0,
                   'undecoded_blob_rows':0, 'after_old_snapshot_rows':0, 'cached_candidate_rows':0}
        rows = [{'direct_text':SECRET}]
        bundle = {'summary':summary,'source_rows_preview':rows}
        self.bundles.append(bundle);self.row_lists.append(rows)
        self._last_bundle = bundle
        return bundle


class PreviewCheckTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(check, 'preview_check implementation is missing')

    def assert_cleared(self, owned):
        self.assertTrue(all(bundle == {} for bundle in owned.bundles))
        self.assertTrue(all(rows == [] for rows in owned.row_lists))
        self.assertIsNone(owned._last_bundle)
        self.assertFalse(any(thread.name=='preview-check-server' for thread in threading.enumerate()))

    def test_actual_first_get_reuses_prefetch_second_get_refreshes_and_closes(self):
        owned = SyntheticOwned()
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            result = check.run(owned)
        self.assertEqual(result['state'], 'verified')
        self.assertEqual((result['first_refresh_calls'],result['second_refresh_calls'],result['total_refresh_calls']), (0,1,1))
        self.assertEqual((result['first_rows'],result['second_rows']), (1,2))
        self.assertEqual((result['bundle_cleared'],result['listener_exited']), (1,1))
        self.assertEqual(owned.calls,2)
        self.assertEqual(output.getvalue(),'')
        self.assertNotIn(SECRET,json.dumps(result))
        self.assertNotIn('http',json.dumps(result))
        for name in ('prefetch_ms','first_get_ms','second_get_ms','close_ms','join_ms'):
            self.assertGreaterEqual(result[name],0)
        self.assert_cleared(owned)

    def test_old_double_read_behavior_fails_without_leaving_a_server(self):
        original = check.source.legacy.preview.serve_bundle
        def old_behavior(bundle, ttl, **kwargs):
            kwargs['use_initial_bundle'] = False
            return original(bundle,ttl,**kwargs)
        owned = SyntheticOwned()
        with patch.object(check.source.legacy.preview,'serve_bundle',old_behavior):
            with self.assertRaisesRegex(check.PreviewCheckError,'^PREVIEW_CHECK_FAILED$'):
                check.run(owned)
        self.assert_cleared(owned)

    def test_failed_second_refresh_has_fixed_error_and_clears_bundle(self):
        owned = SyntheticOwned(fail_second=True)
        with self.assertRaisesRegex(check.PreviewCheckError,'^PREVIEW_CHECK_FAILED$'):
            check.run(owned)
        self.assert_cleared(owned)

    def test_nonloopback_ready_capability_is_refused_before_http(self):
        def invalid_ready(bundle, ttl, **kwargs):
            print(json.dumps({'status':'READY','url':'http://example.invalid/private','summary':bundle['summary']}))
        owned = SyntheticOwned()
        with patch.object(check.source.legacy.preview,'serve_bundle',invalid_ready), \
             patch.object(check.http.client,'HTTPConnection') as connection:
            with self.assertRaisesRegex(check.PreviewCheckError,'^PREVIEW_CHECK_FAILED$'):
                check.run(owned)
            connection.assert_not_called()
        self.assert_cleared(owned)


if __name__=='__main__':
    unittest.main()
