"""Bounded, in-memory structural coverage of QQ MsgBody.content (40800).

This module has no database, file, CLI, network or resource-loading entry point.
Only direct type-1 field 45101 is decoded as strict UTF-8. Quote summaries,
nicknames, recursive 47710 caches, 40900 snapshots and media remain opaque.
Field definitions follow the locally saved QQBackup/nt_msg_db_util 40800 proto;
the intentionally small allowlists do not promote unverified 474xx extensions.

Statuses describe structure, never qualification or reference binding:
* plain_text: only supported direct text elements, with no unknown fields.
* quoted_text: one leading type-7 quote followed by supported direct text;
  its target/author relationship is UNVERIFIED, even if metadata is present.
* mixed_content: readable direct text fragments plus media/unknown structure,
  unsupported ordering, or opaque markers. Text is not the complete message.
* non_text: no readable direct text, with structurally readable elements or
  opaque fields. This does not prove that the original message had no text.
* undecoded: null/empty, malformed, ambiguous critical fields, or over limit.
  No partial text or element list is exposed after a decoding failure.

direct_text is available only for the first three statuses, for explicit local
preview. No status automatically qualifies a row; existing binding/qualification
rules remain separate. Default reprs contain no text or opaque payload values.
"""
from dataclasses import dataclass, field
from typing import Iterable, Iterator


MAX_BYTES = 64 * 1024
MAX_SEGMENTS = 32
STATUSES = ('plain_text', 'quoted_text', 'mixed_content', 'non_text', 'undecoded')
_COMMON = {45001: 0, 45002: 0, 45003: 0, 45004: 2}
_TEXT = {**_COMMON, 45101: 2, 45102: 0}
_QUOTE = {
    **_COMMON, 47401: 0, 47402: 0, 47403: 0, 47404: 0,
    47413: 2, 47421: 2, 47422: 0, 47501: 0, 47502: 2,
    47702: 0, 47703: 2, 47704: 2, 47705: 2, 47706: 2,
    47710: 2, 47711: 0, 47713: 2, 47714: 2, 47715: 2,
}


@dataclass(frozen=True, slots=True)
class Element:
    """Segment type metadata only; no ID, cached text or resource locator."""

    content_type: int
    kind: str
    has_unknown_fields: bool = False


@dataclass(frozen=True, slots=True)
class Result:
    status: str
    direct_text: str | None = field(default=None, repr=False)
    elements: tuple[Element, ...] = ()
    has_unknown_fields: bool = False


class _DecodeError(ValueError):
    """Fixed internal exception with no body-bearing diagnostic payload."""

    def __init__(self, has_unknown_fields: bool = False):
        super().__init__()
        self.has_unknown_fields = has_unknown_fields


def _varint(data: bytes, offset: int) -> tuple[int, int]:
    value = 0
    for index in range(10):
        if offset >= len(data):
            raise _DecodeError()
        byte = data[offset]
        offset += 1
        if index == 9 and byte > 1:
            raise _DecodeError()
        value |= (byte & 127) << (index * 7)
        if byte < 128:
            # Reject overlong encodings as well as truncated/overflow varints.
            if index and byte == 0:
                raise _DecodeError()
            return value, offset
    raise _DecodeError()


def _fields(data: bytes) -> Iterator[tuple[int, int, int | bytes]]:
    offset = 0
    while offset < len(data):
        tag, offset = _varint(data, offset)
        number, wire = tag >> 3, tag & 7
        if not 0 < number < 2**29:
            raise _DecodeError()
        if wire == 0:
            value, offset = _varint(data, offset)
        elif wire in (1, 2, 5):
            if wire == 2:
                size, offset = _varint(data, offset)
            else:
                size = 8 if wire == 1 else 4
            if size > len(data) - offset:
                raise _DecodeError()
            value = data[offset:offset + size]
            offset += size
        else:
            # Deprecated groups have no bounded handling in this projection.
            raise _DecodeError()
        yield number, wire, value


def _element(data: bytes) -> tuple[Element, str | None]:
    fields = list(_fields(data))
    declared = [(wire, value) for number, wire, value in fields if number == 45002]
    if len(declared) != 1 or declared[0][0] != 0:
        raise _DecodeError()
    content_type = declared[0][1]
    if not 0 < content_type < 2**31:
        raise _DecodeError()
    allowed = _TEXT if content_type == 1 else _QUOTE if content_type == 7 else _COMMON
    # Count structurally observed unknown fields even if a later UTF-8 or
    # critical-field failure makes the whole row unavailable for text preview.
    unknown = any(number not in allowed or
                  (number == 45003 and value != 0) or
                  (number in (45004, 47502) and value != b'')
                  for number, _, value in fields)
    seen, direct = set(), None
    for number, wire, value in fields:
        if number not in allowed:
            continue
        if number in seen or wire != allowed[number]:
            raise _DecodeError(unknown)
        seen.add(number)
        if number == 45101:
            try:
                direct = value.decode('utf-8', errors='strict')
            except UnicodeError:
                raise _DecodeError(unknown) from None
            if not direct:
                raise _DecodeError(unknown)
    if content_type == 1 and direct is None:
        raise _DecodeError(unknown)
    kind = 'text' if content_type == 1 else 'quote' if content_type == 7 else 'non_text'
    # Other content types remain opaque, even when their scalar declaration can
    # be read. Their fields never contribute author text, including 45101.
    return Element(content_type, kind, unknown), direct


def decode_message(blob: bytes | None) -> Result:
    """Return one coverage result per row; body errors never escape.

    Size and segment limits apply before retaining an unbounded parse tree.
    Unknown fields are skipped by their wire type; their payload is never walked
    or interpreted. A failure discards every previously decoded text fragment.
    """
    if type(blob) is not bytes or not blob or len(blob) > MAX_BYTES:
        return Result('undecoded')
    elements, text, unknown = [], [], False
    try:
        for number, wire, value in _fields(blob):
            if number != 40800:
                unknown = True
                continue
            if wire != 2 or len(elements) >= MAX_SEGMENTS:
                raise _DecodeError()
            element, direct = _element(value)
            elements.append(element)
            unknown |= element.has_unknown_fields
            if direct is not None:
                text.append(direct)
    except _DecodeError as error:
        return Result('undecoded', has_unknown_fields=unknown or error.has_unknown_fields)
    if not text:
        return Result('non_text', elements=tuple(elements), has_unknown_fields=unknown)
    types = [item.content_type for item in elements]
    if not unknown and all(kind == 1 for kind in types):
        status = 'plain_text'
    elif not unknown and types[0] == 7 and all(kind == 1 for kind in types[1:]):
        status = 'quoted_text'
    else:
        status = 'mixed_content'
    return Result(status, ''.join(text), tuple(elements), unknown)


def summarize_coverage(results: Iterable[Result]) -> dict[str, int]:
    """Fixed aggregate row counts only, with mutually exclusive statuses.

    Accept only this module's Result values. An invalid caller-supplied object
    raises a fixed error rather than creating attacker-selected summary keys.
    This function emits no body, length, field value, identifier or path.
    """
    counts = {'window_rows': 0, **{status + '_rows': 0 for status in STATUSES},
              'direct_text_rows': 0, 'unknown_field_rows': 0}
    for result in results:
        if not isinstance(result, Result) or result.status not in STATUSES:
            raise ValueError('invalid coverage result')
        counts['window_rows'] += 1
        counts[result.status + '_rows'] += 1
        counts['direct_text_rows'] += int(bool(result.direct_text))
        counts['unknown_field_rows'] += int(bool(result.has_unknown_fields))
    return counts
