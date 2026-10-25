"""Synthetic MsgBody fixtures only; never open a database or resource path."""
import json
import unittest

try:
    import message_coverage as coverage
except ModuleNotFoundError as error:
    if error.name != 'message_coverage':
        raise
    coverage = None


def varint(value):
    output = bytearray()
    while value >= 128:
        output.append((value & 127) | 128)
        value >>= 7
    output.append(value)
    return bytes(output)


def field(number, value):
    if isinstance(value, int):
        return varint(number << 3) + varint(value)
    return varint((number << 3) | 2) + varint(len(value)) + value


def segment(kind, *fields):
    return field(45002, kind) + b''.join(fields)


def body(*segments):
    return b''.join(field(40800, item) for item in segments)


def text(value=b'local direct text'):
    return segment(1, field(45101, value))


class MessageCoverageTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(coverage, 'message_coverage implementation is missing')

    def test_plain_text_preserves_direct_segments_without_body_repr(self):
        result = coverage.decode_message(body(text(b'alpha'), text('乙'.encode())))
        self.assertEqual(result.status, 'plain_text')
        self.assertEqual(result.direct_text, 'alpha乙')
        self.assertFalse(result.has_unknown_fields)
        self.assertEqual([item.content_type for item in result.elements], [1, 1])
        self.assertNotIn('alpha', repr(result))
        self.assertNotIn('alpha', repr(result.elements))

    def test_unbound_quote_shape_exposes_only_direct_text(self):
        quote = segment(7, field(47402, 123), field(47404, 456),
                        field(47413, b'CACHED SUMMARY'), field(47710, text(b'CACHED BODY')))
        result = coverage.decode_message(body(quote, text(b'CURRENT')))
        self.assertEqual(result.status, 'quoted_text')
        self.assertEqual(result.direct_text, 'CURRENT')
        self.assertEqual([item.kind for item in result.elements], ['quote', 'text'])

    def test_quote_only_and_nested_cache_never_become_author_text(self):
        quote = segment(7, field(47710, text(b'CACHED')), field(47413, b'SUMMARY'))
        result = coverage.decode_message(body(quote))
        self.assertEqual(result.status, 'non_text')
        self.assertIsNone(result.direct_text)

    def test_mixed_media_keeps_direct_text_as_fragment(self):
        result = coverage.decode_message(body(text(b'caption'), segment(2, field(45403, b'/fake/path'))))
        self.assertEqual(result.status, 'mixed_content')
        self.assertEqual(result.direct_text, 'caption')
        self.assertEqual(result.elements[1].kind, 'non_text')
        self.assertNotIn('/fake/path', repr(result))

    def test_nontext_type_with_text_field_is_not_author_text(self):
        result = coverage.decode_message(body(segment(2, field(45101, b'not direct'))))
        self.assertEqual(result.status, 'non_text')
        self.assertIsNone(result.direct_text)
        self.assertTrue(result.has_unknown_fields)

    def test_unknown_extension_downgrades_complete_text(self):
        for number in (47499, 40900, 47710):
            with self.subTest(number=number):
                result = coverage.decode_message(body(text(b'safe') + field(number, text(b'CACHE'))))
                self.assertEqual(result.status, 'mixed_content')
                self.assertEqual(result.direct_text, 'safe')
                self.assertTrue(result.has_unknown_fields)

    def test_unknown_outer_field_preserves_row_and_marks_incomplete(self):
        result = coverage.decode_message(body(text(b'safe')) + field(40900, text(b'CACHE')))
        self.assertEqual(result.status, 'mixed_content')
        self.assertEqual(result.direct_text, 'safe')
        self.assertTrue(result.has_unknown_fields)
        unknown = coverage.decode_message(field(40900, text(b'CACHE')))
        self.assertEqual(unknown.status, 'non_text')
        self.assertIsNone(unknown.direct_text)

    def test_invalid_utf8_duplicate_text_or_type_yields_no_partial_text(self):
        invalid = [text(b'\xff'), text() + field(45101, b'duplicate'),
                   text() + field(45002, 1), segment(1), text(b''),
                   field(45101, b'missing type')]
        for item in invalid:
            with self.subTest(item=invalid.index(item)):
                result = coverage.decode_message(body(text(b'earlier valid'), item))
                self.assertEqual(result.status, 'undecoded')
                self.assertIsNone(result.direct_text)

    def test_quote_metadata_duplicates_are_not_treated_as_complete(self):
        quote = segment(7, field(47402, 1), field(47402, 2))
        self.assertEqual(coverage.decode_message(body(quote, text())).status, 'undecoded')

    def test_text_media_markers_block_plain_text_classification(self):
        for extra in (field(45003, 1), field(45004, b'opaque')):
            result = coverage.decode_message(body(text() + extra))
            self.assertEqual(result.status, 'mixed_content')
            self.assertEqual(result.direct_text, 'local direct text')
            self.assertTrue(result.has_unknown_fields)

    def test_empty_null_and_wrong_python_type_are_rows(self):
        for value in (None, b'', '', 42, bytearray(b'abc')):
            result = coverage.decode_message(value)
            self.assertEqual(result.status, 'undecoded')
            self.assertIsNone(result.direct_text)

    def test_strict_wire_varint_and_truncation_reject_whole_body(self):
        malformed = [b'\x00', b'\x80', b'\x80' * 10 + b'\x00',
                     b'\x80\x00', b'\xff' * 9 + b'\x02',
                     varint((40800 << 3) | 3), field(40800, 1),
                     varint((40800 << 3) | 2) + b'\x05abc',
                     body(segment(1, field(45101, 2))),
                     body(field(45002, b'bad wire') + field(45101, b'X')),
                     varint((2**29 << 3) | 0) + b'\x01',
                     body(text()) + b'\x0d\x01']
        for index, value in enumerate(malformed):
            with self.subTest(index=index):
                result = coverage.decode_message(value)
                self.assertEqual(result.status, 'undecoded')
                self.assertIsNone(result.direct_text)

    def test_limits_reject_oversize_and_excess_segments(self):
        self.assertEqual(coverage.decode_message(body(*([text(b'x')] * 32))).status, 'plain_text')
        for value in (b'x' * (64 * 1024 + 1), body(*([text()] * 33))):
            result = coverage.decode_message(value)
            self.assertEqual(result.status, 'undecoded')
            self.assertIsNone(result.direct_text)

    def test_unknown_wire_fields_are_opaque_not_recursive(self):
        # Unknown well-formed fixed32/fixed64 values are skipped as bytes.
        extra = varint((49990 << 3) | 5) + b'1234' + varint((49991 << 3) | 1) + b'12345678'
        result = coverage.decode_message(body(text(b'local') + extra))
        self.assertEqual(result.status, 'mixed_content')
        self.assertEqual(result.direct_text, 'local')
        self.assertTrue(result.has_unknown_fields)

    def test_unknown_fields_remain_counted_when_text_decoding_fails(self):
        result = coverage.decode_message(body(text(b'\xff') + field(47499, b'opaque')))
        self.assertEqual(result.status, 'undecoded')
        self.assertIsNone(result.direct_text)
        self.assertTrue(result.has_unknown_fields)
        self.assertEqual(coverage.summarize_coverage([result])['unknown_field_rows'], 1)

    def test_unknown_type_is_retained_as_numeric_metadata_without_text(self):
        result = coverage.decode_message(body(segment(12345, field(47710, text(b'CACHE')))))
        self.assertEqual(result.status, 'non_text')
        self.assertEqual(result.elements[0].content_type, 12345)
        self.assertIsNone(result.direct_text)
        self.assertTrue(result.has_unknown_fields)

    def test_fixed_summary_keys_reject_invalid_caller_objects(self):
        for value in (object(), {'status': 'secret'}, coverage.Result('private value')):
            with self.assertRaisesRegex(ValueError, '^invalid coverage result$'):
                coverage.summarize_coverage([value])

    def test_quote_after_text_does_not_claim_supported_quote_shape(self):
        result = coverage.decode_message(body(text(), segment(7)))
        self.assertEqual(result.status, 'mixed_content')

    def test_summary_has_closed_status_denominator_and_only_safe_counts(self):
        results = [coverage.decode_message(value) for value in (
            body(text(b'SECRET')), body(segment(7), text()),
            body(text(), segment(2)), body(segment(7)), None,
            body(text() + field(47499, b'PRIVATE')))]
        summary = coverage.summarize_coverage(iter(results))
        self.assertEqual(summary, {
            'window_rows': 6, 'plain_text_rows': 1, 'quoted_text_rows': 1,
            'mixed_content_rows': 2, 'non_text_rows': 1, 'undecoded_rows': 1,
            'direct_text_rows': 4, 'unknown_field_rows': 1,
        })
        self.assertNotIn('SECRET', json.dumps(summary))
        self.assertEqual(sum(summary[key] for key in (
            'plain_text_rows', 'quoted_text_rows', 'mixed_content_rows',
            'non_text_rows', 'undecoded_rows')), summary['window_rows'])
        self.assertEqual(coverage.summarize_coverage([])['window_rows'], 0)


if __name__ == '__main__':
    unittest.main()
