"""Synthetic storage tags and bytes only; no SQL or real-source access."""
import json
from itertools import chain, repeat
import unittest

try:
    import storage_diagnostics as diagnostics
except ModuleNotFoundError as error:
    if error.name != 'storage_diagnostics':
        raise
    diagnostics = None


# Hand-encoded field45002=1 and field45101='SECRET', under field40800.
DIRECT_ELEMENT = b'\xd0\xfc\x15\x01\xea\x82\x16\x06SECRET'
WRAPPED = b'\x82\xf6\x13\x0e' + DIRECT_ELEMENT


class StorageDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(diagnostics, 'storage_diagnostics implementation is missing')

    def test_null_and_empty_blob_have_distinct_reasons(self):
        self.assertEqual(diagnostics.diagnose_storage('null', None).reason, 'storage_null')
        self.assertEqual(diagnostics.diagnose_storage('blob', b'').reason, 'storage_empty')
        self.assertIsNone(diagnostics.diagnose_storage('null', None).projected_result)

    def test_sql_text_is_validated_but_never_promoted_to_message_text(self):
        for raw in (b'SECRET', b'{"content":"SECRET"}', b''):
            result = diagnostics.diagnose_storage('text', raw)
            self.assertEqual(result.reason, 'storage_text')
            self.assertIsNone(result.projected_result)
            self.assertNotIn('SECRET', repr(result))

    def test_invalid_sql_text_utf8_is_a_fixed_reason_without_exception(self):
        result = diagnostics.diagnose_storage('text', b'\xffSECRET')
        self.assertEqual(result.reason, 'storage_text_bad_utf8')
        self.assertIsNone(result.projected_result)
        self.assertNotIn('SECRET', repr(result))

    def test_only_blob_decoded_by_existing_decoder_has_a_projection(self):
        result = diagnostics.diagnose_storage('blob', WRAPPED)
        self.assertEqual(result.reason, 'blob_decoded')
        self.assertEqual(result.projected_result.status, 'plain_text')
        self.assertEqual(result.projected_result.direct_text, 'SECRET')
        self.assertNotIn('SECRET', repr(result))

    def test_malformed_blob_has_no_partial_projection(self):
        for raw in (b'\xff', b'\x00', WRAPPED + b'\x80'):
            result = diagnostics.diagnose_storage('blob', raw)
            self.assertEqual(result.reason, 'blob_undecoded')
            self.assertIsNone(result.projected_result)

    def test_raw_element_is_not_rewrapped_or_guessed_into_text(self):
        # Existing decoder sees well-formed unknown outer fields; preserve its
        # opaque non_text result, with no new raw-element inference here.
        result = diagnostics.diagnose_storage('blob', DIRECT_ELEMENT)
        self.assertEqual(result.reason, 'blob_decoded')
        self.assertEqual(result.projected_result.status, 'non_text')
        self.assertIsNone(result.projected_result.direct_text)
        self.assertTrue(result.projected_result.has_unknown_fields)

    def test_wrong_sql_type_or_inconsistent_adapter_values_stay_other(self):
        for storage_type, raw in (
            ('integer', b'123'), ('real', b'1.5'), ('NULL', None),
            ('private supplied tag', WRAPPED), ('null', WRAPPED),
            ('blob', None), ('blob', bytearray(WRAPPED)),
            ('text', None), ('text', 'SECRET'), (None, WRAPPED),
        ):
            result = diagnostics.diagnose_storage(storage_type, raw)
            self.assertEqual(result.reason, 'storage_other')
            self.assertIsNone(result.projected_result)
            self.assertNotIn('SECRET', repr(result))
            self.assertNotIn('private supplied tag', repr(result))

    def test_blob_and_text_limits_are_classified_before_decoding(self):
        oversized = b'\xff' * (64 * 1024 + 1)
        for sql_type, expected in (('blob', 'blob_over_limit'), ('text', 'storage_text_over_limit')):
            result = diagnostics.diagnose_storage(sql_type, oversized)
            self.assertEqual(result.reason, expected)
            self.assertIsNone(result.projected_result)

    def test_analyze_values_and_summary_have_closed_fixed_count_denominators(self):
        values = [
            ('null', None), ('blob', b''), ('text', b'SECRET'), ('text', b'\xff'),
            ('integer', b'42'), ('blob', b'x' * (64 * 1024 + 1)),
            ('blob', WRAPPED), ('blob', b'\xff'), ('text', b'x' * (64 * 1024 + 1)),
        ]
        expected = {
            'window_rows': 9, 'storage_null_rows': 1, 'storage_empty_rows': 1,
            'storage_text_rows': 1, 'storage_text_bad_utf8_rows': 1,
            'storage_text_over_limit_rows': 1, 'storage_other_rows': 1,
            'blob_over_limit_rows': 1, 'blob_decoded_rows': 1, 'blob_undecoded_rows': 1,
        }
        self.assertEqual(diagnostics.analyze_values(iter(values)), expected)
        results = [diagnostics.diagnose_storage(kind, raw) for kind, raw in values]
        self.assertEqual(diagnostics.summarize_storage(iter(results)), expected)
        self.assertEqual(sum(value for key, value in expected.items() if key != 'window_rows'), 9)
        self.assertNotIn('SECRET', json.dumps(expected))
        empty = diagnostics.analyze_values([])
        self.assertEqual(empty['window_rows'], 0)
        self.assertTrue(all(value == 0 for value in empty.values()))

    def test_summary_rejects_untrusted_dynamic_keys_without_echo(self):
        for item in (object(), {'reason': 'SECRET'}, diagnostics.StorageDiagnostic('SECRET')):
            with self.assertRaisesRegex(ValueError, '^invalid storage diagnostic$'):
                diagnostics.summarize_storage([item])

    def test_null_window_rows_are_absence_not_blob_decoder_failures(self):
        # Reproduce only the reported count distribution with synthetic bytes;
        # no real source or payload is loaded into this regression.
        values = chain(repeat(('null', None), 1408), repeat(('blob', WRAPPED), 4717))
        self.assertEqual(diagnostics.analyze_values(values), {
            'window_rows': 6125, 'storage_null_rows': 1408, 'storage_empty_rows': 0,
            'storage_text_rows': 0, 'storage_text_bad_utf8_rows': 0,
            'storage_text_over_limit_rows': 0, 'storage_other_rows': 0,
            'blob_over_limit_rows': 0, 'blob_decoded_rows': 4717, 'blob_undecoded_rows': 0,
        })


if __name__ == '__main__':
    unittest.main()
