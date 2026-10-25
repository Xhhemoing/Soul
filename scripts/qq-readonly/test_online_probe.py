import unittest
import online_source as source
import probe_online as probe


class ProbeTests(unittest.TestCase):
    def test_sanitized_record_retains_counts_after_bundle_is_cleared(self):
        bundle={'summary':{'kind':'online_acquisition','window_rows':2,'owner_rows':1,'direct_text_rows':1,
                 'primary_body_missing_rows':1,'undecoded_blob_rows':0,'after_old_snapshot_rows':1,'cached_candidate_rows':0},
                'storage_diagnostics':{'window_rows':2,'storage_null_rows':1},
                'historical_null_comparison':{'original_null_rows':1,'online_still_null_rows':1}}
        record=probe.safe_record(bundle)
        source.legacy.preview._clear(bundle)
        self.assertEqual(record['storage']['storage_null_rows'],1)
        self.assertEqual(record['comparison']['original_null_rows'],1)
        self.assertEqual(record['summary']['window_rows'],2)


if __name__=='__main__':unittest.main()
