"""Pure storage-layer diagnostics for typeof(40800) + CAST(40800 AS BLOB).

The caller supplies SQL's original type separately from its byte projection;
non-BLOB values must not first be replaced by null. This module never executes
SQL, reads a file, opens a source, logs a body or infers a new envelope format.
Only original SQL BLOB values enter the unchanged message coverage decoder.
SQL TEXT is checked as strict UTF-8, then discarded without text projection.

Reasons are mutually exclusive storage/decoder outcomes, not root-cause claims:
blob_decoded includes opaque non_text/mixed structures understood only at the
wire level by the existing decoder. It does not mean full rendering, a matched
quote, or automatic qualification. blob_undecoded deliberately does not guess
whether an unsupported envelope, bad UTF-8 or another schema issue caused it.
"""
from dataclasses import dataclass, field
from typing import Iterable

from message_coverage import MAX_BYTES, Result, decode_message


REASONS = (
    'storage_null', 'storage_empty', 'storage_text', 'storage_text_bad_utf8',
    'storage_text_over_limit', 'storage_other', 'blob_over_limit',
    'blob_decoded', 'blob_undecoded',
)


@dataclass(frozen=True, slots=True)
class StorageDiagnostic:
    """No original value retained; the optional local projection is repr-safe."""

    reason: str
    projected_result: Result | None = field(default=None, repr=False)


def diagnose_storage(storage_type: str, raw: bytes | None) -> StorageDiagnostic:
    """Classify one SQL value without emitting or guessing its text.

    typeof() returns exact lowercase SQLite labels. Unrecognized labels and
    inconsistent adapter values use storage_other rather than echoing inputs.
    storage_empty means an original SQL BLOB with zero bytes; SQL empty TEXT
    remains storage_text, preserving the storage distinction. Both TEXT and
    BLOB are bounded before UTF-8/Protobuf parsing. Only successful existing
    decoder results are projected; no raw-element rewrapping is attempted.
    """
    if storage_type == 'null' and raw is None:
        return StorageDiagnostic('storage_null')
    if type(raw) is not bytes:
        return StorageDiagnostic('storage_other')
    if storage_type == 'text':
        if len(raw) > MAX_BYTES:
            return StorageDiagnostic('storage_text_over_limit')
        try:
            raw.decode('utf-8', errors='strict')
        except UnicodeError:
            return StorageDiagnostic('storage_text_bad_utf8')
        return StorageDiagnostic('storage_text')
    if storage_type != 'blob':
        return StorageDiagnostic('storage_other')
    if not raw:
        return StorageDiagnostic('storage_empty')
    if len(raw) > MAX_BYTES:
        return StorageDiagnostic('blob_over_limit')
    projected = decode_message(raw)
    if projected.status == 'undecoded':
        return StorageDiagnostic('blob_undecoded')
    return StorageDiagnostic('blob_decoded', projected)


def summarize_storage(results: Iterable[StorageDiagnostic]) -> dict[str, int]:
    """Return fixed counts only; every row has exactly one reason bucket."""
    counts = {'window_rows': 0, **{reason + '_rows': 0 for reason in REASONS}}
    for result in results:
        if not isinstance(result, StorageDiagnostic) or result.reason not in REASONS:
            raise ValueError('invalid storage diagnostic')
        counts['window_rows'] += 1
        counts[result.reason + '_rows'] += 1
    return counts


def analyze_values(values: Iterable[tuple[str, bytes | None]]) -> dict[str, int]:
    """Stream (original SQL type, raw CAST bytes) into safe aggregate counts."""
    return summarize_storage(diagnose_storage(kind, raw) for kind, raw in values)
