"""Synthetic fixed-schema cache copies; never load an actual cache or source."""
import unittest

try:
    import cached_body as cache
except ModuleNotFoundError as error:
    if error.name != 'cached_body':
        raise
    cache = None


IDENTITY = {'id': 101, 'seq': 202, 'peer': '303', 'group': 303,
            'author': 404, 'time': 505, 'sender_uid': 'synthetic-uid'}
FIELDS = {'id': 40001, 'seq': 40003, 'peer': 40021, 'group': 40030,
          'author': 40033, 'time': 40050, 'sender_uid': 40020}


def varint(value):
    if value < 0:
        value += 2**64
    output = bytearray()
    while value >= 128:
        output.append((value & 127) | 128)
        value >>= 7
    output.append(value)
    return bytes(output)


def field(number, value):
    if type(value) is int:
        return varint(number << 3) + varint(value)
    if type(value) is str:
        value = value.encode('utf-8')
    return varint((number << 3) | 2) + varint(len(value)) + value


def text(value=b'HOST DIRECT'):
    return field(45002, 1) + field(45101, value)


def content(identity=None, segments=None, *, omit=(), extra=b''):
    identity = IDENTITY if identity is None else identity
    segments = (text(),) if segments is None else segments
    return (b''.join(field(FIELDS[key], value) for key, value in identity.items() if key not in omit)
            + b''.join(field(40800, segment) for segment in segments) + extra)


def body(*contents):
    return b''.join(field(40900, item) for item in contents)


class CachedBodyTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(cache, 'cached_body implementation is missing')

    def test_unique_full_identity_uses_direct_content_segments_and_safe_repr(self):
        result = cache.find_cached_body(body(content()), IDENTITY)
        self.assertEqual(result.reason, 'matched_cache_copy')
        self.assertEqual(result.direct_text, 'HOST DIRECT')
        self.assertEqual(result.projected_result.status, 'plain_text')
        self.assertNotIn('HOST DIRECT', repr(result))
        self.assertNotIn('synthetic-uid', repr(result))

    def test_embedded_reference_identity_cannot_replace_host_identity(self):
        other = dict(IDENTITY, id=999)
        quote = field(45002, 7) + field(47710, text(b'REFERENCE CACHE'))
        blob = body(content(other, (quote,)))
        result = cache.find_cached_body(blob, IDENTITY)
        self.assertEqual(result.reason, 'no_match')
        self.assertIsNone(result.direct_text)

    def test_each_identity_conflict_including_cross_group_same_seq_is_no_match(self):
        for key, value in (('id', 999), ('seq', 999), ('peer', 'other-group'),
                           ('group', 999), ('author', 999), ('time', 999),
                           ('sender_uid', 'other-uid')):
            with self.subTest(key=key):
                result = cache.find_cached_body(body(content(dict(IDENTITY, **{key: value}))), IDENTITY)
                self.assertEqual(result.reason, 'no_match')
                self.assertIsNone(result.direct_text)

    def test_every_required_identity_field_must_physically_appear(self):
        for key in FIELDS:
            with self.subTest(key=key):
                result = cache.find_cached_body(body(content(omit=(key,))), IDENTITY)
                self.assertEqual(result.reason, 'identity_missing')
                self.assertIsNone(result.projected_result)

    def test_missing_zero_scalar_is_not_default_presence(self):
        expected = dict(IDENTITY, seq=0)
        result = cache.find_cached_body(body(content(expected, omit=('seq',))), expected)
        self.assertEqual(result.reason, 'identity_missing')
        present = cache.find_cached_body(body(content(expected)), expected)
        self.assertEqual(present.reason, 'matched_cache_copy')

    def test_duplicate_identity_rejected_even_when_values_equal(self):
        for key, number in FIELDS.items():
            with self.subTest(key=key):
                result = cache.find_cached_body(body(content(extra=field(number, IDENTITY[key]))), IDENTITY)
                self.assertEqual(result.reason, 'identity_duplicate')
                self.assertIsNone(result.direct_text)

    def test_optional_source_uid_is_never_inferred_as_author(self):
        expected = {key: value for key, value in IDENTITY.items() if key != 'sender_uid'}
        result = cache.find_cached_body(body(content(omit=('sender_uid',))), expected)
        self.assertEqual(result.reason, 'matched_cache_copy')
        missing = cache.find_cached_body(body(content(omit=('sender_uid',))), IDENTITY)
        self.assertEqual(missing.reason, 'identity_missing')

    def test_duplicate_full_matches_are_ambiguous_including_identical_copies(self):
        result = cache.find_cached_body(body(content(), content()), IDENTITY)
        self.assertEqual(result.reason, 'ambiguous_match')
        self.assertIsNone(result.projected_result)
        other = content(dict(IDENTITY, id=999))
        unique = cache.find_cached_body(body(other, content()), IDENTITY)
        self.assertEqual(unique.reason, 'matched_cache_copy')

    def test_no_segments_or_summary_only_never_become_text(self):
        for extra in (b'', field(40801, text(b'SUMMARY')), field(40802, text(b'SUMMARY2'))):
            result = cache.find_cached_body(body(content(segments=(), extra=extra)), IDENTITY)
            self.assertEqual(result.reason, 'empty_message')
            self.assertIsNone(result.direct_text)

    def test_quote_cache_and_summary_do_not_become_current_author_text(self):
        quote = field(45002, 7) + field(47413, b'SUMMARY') + field(47710, text(b'QUOTED CACHE'))
        only_quote = cache.find_cached_body(body(content(segments=(quote,))), IDENTITY)
        self.assertEqual(only_quote.reason, 'matched_cache_copy')
        self.assertIsNone(only_quote.direct_text)
        direct = cache.find_cached_body(body(content(segments=(quote, text(b'CURRENT')))), IDENTITY)
        self.assertEqual(direct.direct_text, 'CURRENT')
        self.assertEqual(direct.projected_result.status, 'quoted_text')

    def test_unknown_outer_content_or_message_fields_are_not_bound(self):
        for blob, reason in (
            (body(content()) + field(40901, b'opaque'), 'cache_unknown'),
            (body(content(extra=field(49999, b'opaque'))), 'cache_unknown'),
            (body(content(segments=(text() + field(47499, b'opaque'),))), 'message_unknown'),
        ):
            result = cache.find_cached_body(blob, IDENTITY)
            self.assertEqual(result.reason, reason)
            self.assertIsNone(result.direct_text)

    def test_wrong_wire_and_malformed_container_never_project(self):
        for blob in (b'\x80', b'\x00', field(40900, 1),
                     body(content(omit=('id',), extra=field(40001, b'wrong wire'))),
                     body(content(segments=(), extra=field(40800, 1))),
                     field(40900, body(content()))):
            result = cache.find_cached_body(blob, IDENTITY)
            self.assertEqual(result.reason, 'cache_malformed')
            self.assertIsNone(result.direct_text)

    def test_bad_identity_utf8_never_leaks_or_matches(self):
        for key in ('peer', 'sender_uid'):
            result = cache.find_cached_body(body(content(omit=(key,), extra=field(FIELDS[key], b'\xffSECRET'))), IDENTITY)
            self.assertEqual(result.reason, 'identity_invalid')
            self.assertNotIn('SECRET', repr(result))

    def test_bad_body_utf8_is_message_failure_without_partial_text(self):
        result = cache.find_cached_body(body(content(segments=(text(), text(b'\xff')))), IDENTITY)
        self.assertEqual(result.reason, 'message_undecoded')
        self.assertIsNone(result.direct_text)

    def test_limits_cover_bytes_candidates_and_message_segments(self):
        self.assertEqual(cache.find_cached_body(b'x' * (64 * 1024 + 1), IDENTITY).reason, 'cache_over_limit')
        self.assertEqual(cache.find_cached_body(body(*([content()] * 33)), IDENTITY).reason, 'cache_limit')
        self.assertEqual(cache.find_cached_body(body(*([content()] * 32)), IDENTITY).reason, 'ambiguous_match')
        self.assertEqual(cache.find_cached_body(body(content(segments=[text()] * 33)), IDENTITY).reason, 'cache_limit')
        self.assertEqual(cache.find_cached_body(body(content(segments=[text()] * 32)), IDENTITY).reason, 'matched_cache_copy')

    def test_invalid_expected_metadata_has_fixed_safe_reason(self):
        for expected in (None, {}, dict(IDENTITY, seq=True), dict(IDENTITY, peer=''),
                         dict(IDENTITY, peer='\ud800'), dict(IDENTITY, extra='SECRET')):
            result = cache.find_cached_body(body(content()), expected)
            self.assertEqual(result.reason, 'invalid_expected')
            self.assertIsNone(result.direct_text)
            self.assertNotIn('SECRET', repr(result))

    def test_signed_int64_message_id_matches_exactly(self):
        expected = dict(IDENTITY, id=-123)
        self.assertEqual(cache.find_cached_body(body(content(expected)), expected).reason, 'matched_cache_copy')

    def test_null_empty_wrong_input_and_no_matching_content_are_explicit(self):
        for blob, reason in ((None, 'cache_null'), (b'', 'cache_empty'), ('SECRET', 'cache_malformed')):
            result = cache.find_cached_body(blob, IDENTITY)
            self.assertEqual(result.reason, reason)
            self.assertIsNone(result.direct_text)
        self.assertEqual(cache.find_cached_body(body(content(dict(IDENTITY, id=999))), IDENTITY).reason, 'no_match')


if __name__ == '__main__':
    unittest.main()
