"""Strict same-message 40900 cache-copy candidates, with no recursive fallback.

Schema verified at QQBackup/nt_msg_db_util commit
317024ce2c5e3482fdf9f310a5a7159ab4927e34, msgdb/proto/group_40900.proto:
Body has repeated Content at 40900; Content has repeated MsgContent bytes at
40800. There is no intervening CacheMessage wrapper. Only those 40800 segments
are rewrapped as MsgBody and passed to the unchanged message_coverage decoder.

All six expected identity keys (id,seq,peer,group,author,time) must physically
occur once and match. sender_uid is additionally required when supplied by the
caller. Its value is never inferred from author or another row. Unknown fields,
incomplete identities, malformed candidates and multiple matches fail closed.
Summary/cache payloads at 40801/40802/41999 and quote caches at 47413/47710 are
never recursively searched. No source, path, database, endpoint or CLI is used.

A matched_cache_copy is ALWAYS a cache-source candidate, never strict recovered
qualification, quote binding or a claim of complete original message content.
No identity value or body appears in default result reprs.
"""
from dataclasses import dataclass, field

from message_coverage import MAX_BYTES, MAX_SEGMENTS, Result, _DecodeError, _fields, decode_message


MAX_CANDIDATES = 32
REASONS = (
    'cache_null', 'cache_empty', 'cache_over_limit', 'cache_malformed',
    'cache_limit', 'invalid_expected', 'cache_unknown', 'identity_missing',
    'identity_duplicate', 'identity_invalid', 'no_match', 'ambiguous_match',
    'empty_message', 'message_undecoded', 'message_unknown', 'matched_cache_copy',
)
# Wire types and signed scalar widths are copied from the fixed proto above.
_IDENTITY = {
    'id': (40001, 0, 64), 'seq': (40003, 0, 64),
    'peer': (40021, 2, None), 'group': (40030, 0, 32),
    'author': (40033, 0, 32), 'time': (40050, 0, 64),
    'sender_uid': (40020, 2, None),
}
_KEYS = {number: key for key, (number, _, _) in _IDENTITY.items()}
_REQUIRED = frozenset(('id', 'seq', 'peer', 'group', 'author', 'time'))
_KNOWN = {
    40001: 0, 40002: 0, 40003: 0, 40006: 0, 40008: 0, 40009: 0,
    40010: 0, 40011: 0, 40012: 0, 40013: 0, 40016: 0,
    40020: 2, 40021: 2, 40030: 0, 40033: 0, 40041: 0,
    40050: 0, 40058: 0, 40093: 2, 40094: 2,
    40800: 2, 40801: 2, 40802: 2, 41999: 2,
    40720: 0, 40721: 0, 49082: 0,
}
_REPEATED = frozenset((40800, 40801, 40802))


@dataclass(frozen=True, slots=True)
class CachedBodyResult:
    reason: str
    direct_text: str | None = field(default=None, repr=False)
    projected_result: Result | None = field(default=None, repr=False)


class _CacheError(ValueError):
    def __init__(self, reason):
        super().__init__()
        self.reason = reason


def _valid_expected(expected):
    if type(expected) is not dict or not _REQUIRED <= expected.keys() or expected.keys() - _IDENTITY.keys():
        return False
    for key, value in expected.items():
        _, wire, bits = _IDENTITY[key]
        if wire == 0:
            if type(value) is not int or not -(2**(bits - 1)) <= value < 2**(bits - 1):
                return False
        else:
            if type(value) is not str or not value or len(value) > MAX_BYTES:
                return False
            try:
                if len(value.encode('utf-8', errors='strict')) > MAX_BYTES:
                    return False
            except UnicodeError:
                return False
    return True


def _identity_value(key, value):
    _, wire, bits = _IDENTITY[key]
    if wire == 2:
        try:
            decoded = value.decode('utf-8', errors='strict')
        except UnicodeError:
            raise _CacheError('identity_invalid') from None
        if not decoded:
            raise _CacheError('identity_invalid')
        return decoded
    signed = value - 2**64 if value >= 2**63 else value
    if not -(2**(bits - 1)) <= signed < 2**(bits - 1):
        raise _CacheError('identity_invalid')
    return signed


def _content(data, required):
    identity, segments, seen, unknown = {}, [], set(), False
    for number, wire, value in _fields(data):
        if number == 40900:
            # Body is not a valid Content payload; never try another nesting.
            raise _CacheError('cache_malformed')
        if number not in _KNOWN:
            unknown = True
            continue
        if number in seen and number not in _REPEATED:
            raise _CacheError('identity_duplicate' if number in _KEYS else 'cache_malformed')
        if wire != _KNOWN[number]:
            raise _CacheError('cache_malformed')
        seen.add(number)
        if number in _KEYS:
            key = _KEYS[number]
            identity[key] = _identity_value(key, value)
        elif number == 40800:
            if len(segments) >= MAX_SEGMENTS:
                raise _CacheError('cache_limit')
            segments.append(value)
    if not required <= identity.keys():
        raise _CacheError('identity_missing')
    return identity, segments, unknown


def _encode_varint(value):
    output = bytearray()
    while value >= 128:
        output.append((value & 127) | 128)
        value >>= 7
    output.append(value)
    return bytes(output)


def find_cached_body(cache_blob: bytes | None, expected: dict) -> CachedBodyResult:
    """Project only a unique, complete, exact-identity cache copy candidate.

    The byte cap bounds the entire cache; at most 32 Content candidates and
    32 MsgContent segments per candidate are inspected. All candidates must be
    structurally valid and carry complete required identity. Identical matching
    duplicates are still ambiguous. On every failure no partial text escapes.
    """
    if cache_blob is None:
        return CachedBodyResult('cache_null')
    if type(cache_blob) is not bytes:
        return CachedBodyResult('cache_malformed')
    if not cache_blob:
        return CachedBodyResult('cache_empty')
    if len(cache_blob) > MAX_BYTES:
        return CachedBodyResult('cache_over_limit')
    if not _valid_expected(expected):
        return CachedBodyResult('invalid_expected')
    matches, candidate_count, unknown = [], 0, False
    try:
        for number, wire, value in _fields(cache_blob):
            if number != 40900:
                unknown = True
                continue
            if wire != 2:
                raise _CacheError('cache_malformed')
            candidate_count += 1
            if candidate_count > MAX_CANDIDATES:
                raise _CacheError('cache_limit')
            identity, segments, has_unknown = _content(value, expected.keys())
            unknown |= has_unknown
            if all(identity[key] == value for key, value in expected.items()):
                matches.append(segments)
    except _DecodeError:
        return CachedBodyResult('cache_malformed')
    except _CacheError as error:
        return CachedBodyResult(error.reason)
    if unknown:
        return CachedBodyResult('cache_unknown')
    if len(matches) > 1:
        return CachedBodyResult('ambiguous_match')
    if not matches:
        return CachedBodyResult('no_match')
    if not matches[0]:
        return CachedBodyResult('empty_message')
    tag = _encode_varint((40800 << 3) | 2)
    blob = b''.join(tag + _encode_varint(len(segment)) + segment for segment in matches[0])
    if len(blob) > MAX_BYTES:
        return CachedBodyResult('cache_limit')
    projected = decode_message(blob)
    if projected.status == 'undecoded':
        return CachedBodyResult('message_undecoded')
    if projected.has_unknown_fields:
        return CachedBodyResult('message_unknown')
    return CachedBodyResult('matched_cache_copy', projected.direct_text, projected)
