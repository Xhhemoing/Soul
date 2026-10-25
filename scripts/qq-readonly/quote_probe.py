"""Bounded quote diagnostics; no text, identifiers, eligibility or recovery output.

Only direct MsgBody(40800) -> type7 -> known reference fields are inspected.
47400, 47413 and 47710 are opaque. 47423 is a lightweight separate projection.
47403 has conflicting public descriptions and never establishes author identity.
"""
import time
from dataclasses import dataclass, field

from cached_body import REASONS, find_cached_body, _valid_expected
from message_coverage import MAX_BYTES, MAX_SEGMENTS, _DecodeError, _fields
import online_source as source

MAX_ROWS = 100000
MAX_TOTAL_BYTES = 16 * 1024 * 1024
_REFERENCE = {'id': (47416, 0, 'id'), 'seq': (47402, 0, 'seq'),
              'time': (47404, 0, 'time'), 'uid': (40020, 2, 'sender_uid'),
              'peer': (40021, 2, 'peer'), 'author': (47403, 0, 'author')}
_KNOWN = {45001, 45002, 45003, 45004, 40020, 40021, 47401, 47402, 47403,
          47404, 47405, 47407, 47410, 47411, 47413, 47415, 47416, 47418,
          47419, 47421, 47422, 47423, 47424, 47425, 48101}
_STRUCTURE = ('quote_elements', 'malformed_blobs', 'over_limit_blobs',
              'unavailable_blobs', 'unknown_fields', 'cached_elements_present',
              'cached_elements', 'cached_direct45101_fields', 'cached_structure_invalid',
              'host_direct45101_fields', 'complete_reference_metadata_elements')
_FIELD_COUNTS = tuple(name + '_' + state for name in _REFERENCE
                      for state in ('missing', 'match', 'conflict', 'invalid')) + ('id_unavailable',)
_COUNTS = ('original_targets', 'target_not_found', 'target_identity_conflict',
           'target_not_null', 'current_null_targets', 'target_sequence_invalid',
           'target_sequence_unique', 'target_sequence_ambiguous', 'target_sequence_not_checked',
           'host_metadata_rows', 'candidate_hosts',
           'targets_with_hosts', 'multiple_host_targets', 'unique_host_metadata_targets',
           'host_body_over_limit', 'host_cache_over_limit', 'host_body_nonblob',
           'host_cache_nonblob', 'payload_bytes_read', 'primary_missing_targets',
           'qualification_not_run', 'reference_id_unavailable_targets',
           'bound_quote_projection_rows', 'bound_quote_projection_nonempty_rows',
           'bound_quote_projection_characters_total')
_UID_SIZE = 'length(CAST([40020] AS BLOB))'
_META = ('[40001],[40003],CASE WHEN ' + _UID_SIZE + '<=65536 THEN CAST([40020] AS BLOB) END,'
         '[40021],[40027],[40030],[40033],[40050]')


def _structure():
    return dict.fromkeys((*_STRUCTURE, *_FIELD_COUNTS), 0)


def _single(fields, number, wire):
    selected = [(w, v) for n, w, v in fields if n == number]
    if not selected:
        return 'missing', None
    if len(selected) != 1 or selected[0][0] != wire:
        return 'invalid', None
    return 'present', selected[0][1]


def _direct_text_count(fields):
    """Count direct fields, never decode or retain text."""
    return sum(n == 45101 and w == 2 for n, w, _ in fields)


def inspect_blob(blob, expected, *, reference_id=None):
    """Atomic structural result: malformed input emits no partial counts."""
    result = _structure()
    if type(blob) is not bytes or not blob:
        result['unavailable_blobs'] = 1
        return result
    if len(blob) > MAX_BYTES:
        result['over_limit_blobs'] = 1
        return result
    if not _valid_expected(expected):
        result['malformed_blobs'] = 1
        return result
    try:
        outer = list(_fields(blob))
        if len(outer) > MAX_SEGMENTS:
            raise _DecodeError()
        for number, wire, raw in outer:
            if number != 40800:
                result['unknown_fields'] += 1
                continue
            if wire != 2:
                raise _DecodeError()
            element = list(_fields(raw))
            state, kind = _single(element, 45002, 0)
            if state != 'present':
                raise _DecodeError()
            if kind == 1:
                result['host_direct45101_fields'] += _direct_text_count(element)
                continue
            if kind != 7:
                continue
            result['quote_elements'] += 1
            result['unknown_fields'] += sum(n not in _KNOWN for n, _, _ in element)
            states = {}
            for label, (tag, expected_wire, key) in _REFERENCE.items():
                state, value = _single(element, tag, expected_wire)
                if state == 'present':
                    if expected_wire == 2:
                        try:
                            value = value.decode('utf-8', errors='strict')
                        except UnicodeError:
                            state = 'invalid'
                    elif value >= (2**64 if label == 'id' else 2**32):
                        state = 'invalid'
                    elif label == 'id' and value >= 2**63:
                        # WeQ declares 47416 uint64; SQLite/cache expectations
                        # use signed int64. Compare the identical 64-bit bit
                        # pattern, as cached_body does, without changing IDs.
                        value -= 2**64
                    if state == 'present':
                        if label == 'id':
                            state = ('unavailable' if type(reference_id) is not int else
                                     'match' if value == reference_id else 'conflict')
                        else:
                            state = 'match' if value == expected[key] else 'conflict'
                result[label + '_' + state] += 1
                states[label] = state
            # An observed match is metadata only, never an eligibility decision.
            # UID is the author evidence; 47403 alone can never suffice.
            # Group replies may omit peer; caller must prove group/partition.
            result['complete_reference_metadata_elements'] += int(
                all(states[key] == 'match' for key in ('id', 'seq', 'time', 'uid'))
                and states['peer'] in ('missing', 'match')
                and states['author'] in ('missing', 'match'))
            cached = [(w, value) for n, w, value in element if n == 47423]
            result['cached_elements_present'] += int(bool(cached))
            if len(cached) > MAX_SEGMENTS:
                raise _DecodeError()
            for cached_wire, cached_raw in cached:
                if cached_wire != 2:
                    result['cached_structure_invalid'] += 1
                    continue
                fields = list(_fields(cached_raw))
                state, cached_kind = _single(fields, 45002, 0)
                if state != 'present':
                    result['cached_structure_invalid'] += 1
                    continue
                result['cached_elements'] += 1
                if cached_kind == 1:
                    result['cached_direct45101_fields'] += _direct_text_count(fields)
        return result
    except (_DecodeError, TypeError, ValueError):
        result = _structure()
        result['malformed_blobs'] = 1
        return result


@dataclass(frozen=True, slots=True)
class QuoteProjection:
    """Independent quote projection. Caller must prove source scope/uniqueness."""
    reason: str = 'unavailable'
    text: str | None = field(default=None, repr=False)


def project_quote(blob, expected, reply_id):
    """In-memory only; never host text, summary, recursive fallback or original body.

    Matching metadata is not source authorization. diagnose additionally checks
    the archive anchor, current NULL, same group/typed partition, globally unique
    seq and a single host before it counts this as a bound quote projection.
    """
    counts = inspect_blob(blob, expected, reference_id=reply_id)
    if (counts['quote_elements'] != 1 or counts['complete_reference_metadata_elements'] != 1
            or counts['unknown_fields'] or counts['malformed_blobs']):
        return QuoteProjection()
    text = []
    allowed = {45001: 0, 45002: 0, 45003: 0, 45004: 2, 45101: 2, 45102: 0}
    try:
        for number, wire, raw in _fields(blob):
            if number != 40800 or wire != 2:
                return QuoteProjection()
            fields = list(_fields(raw))
            if _single(fields, 45002, 0) != ('present', 7):
                continue
            cached = [(w, value) for n, w, value in fields if n == 47423]
            if not cached or len(cached) > MAX_SEGMENTS:
                return QuoteProjection()
            for cached_wire, cached_raw in cached:
                if cached_wire != 2:
                    return QuoteProjection()
                seen = set()
                nested = list(_fields(cached_raw))
                for tag, tag_wire, value in nested:
                    if tag in seen or allowed.get(tag) != tag_wire:
                        return QuoteProjection()
                    if (tag == 45003 and value != 0) or (tag == 45004 and value != b''):
                        return QuoteProjection()
                    seen.add(tag)
                if _single(nested, 45002, 0) != ('present', 1):
                    return QuoteProjection()
                state, value = _single(nested, 45101, 2)
                if state != 'present':
                    return QuoteProjection()
                direct = value.decode('utf-8', errors='strict')
                if not direct:
                    return QuoteProjection()
                text.append(direct)
        return QuoteProjection('matched_quote_projection', ''.join(text)) if text else QuoteProjection()
    except (_DecodeError, UnicodeError, TypeError, ValueError):
        return QuoteProjection()


def _rows(db, sql, params, metadata_budget=None):
    rows = []
    for row in db.execute(sql + ' LIMIT 100001', params):
        if len(rows) >= MAX_ROWS:
            source.fail('ROW_LIMIT')
        if metadata_budget is not None:
            size = row[-1]
            if size is not None:
                if type(size) is not int or size < 0 or size > MAX_BYTES:
                    source.fail('METADATA_LIMIT')
                metadata_budget['used'] += size
                if metadata_budget['used'] > MAX_TOTAL_BYTES:
                    source.fail('METADATA_LIMIT')
        rows.append(row)
    return rows


def _group_ok(row, group):
    return str(row[3]) == str(group) and row[5] in (None, 0, '0', str(group), int(group))


def _partition(value):
    if type(value) is int:
        return 'integer'
    if type(value) is str and value and value.isascii() and value.isdecimal():
        return 'text'
    source.fail('SOURCE_MAPPING_UNCONFIRMED')


def diagnose(db, group, historical, start, end):
    """Caller owns the readonly transaction; never starts a real source itself."""
    if type(historical) is not dict or len(historical) > MAX_ROWS:
        source.fail('SOURCE_MAPPING_UNCONFIRMED')
    columns = {str(row[1]) for row in db.execute('PRAGMA table_info(group_msg_table)')}
    if not {'40001','40003','40020','40021','40027','40030','40033','40050',
            '40850','40800','40900'} <= columns:
        source.fail('SCHEMA_UNCONFIRMED')
    result = dict.fromkeys((*_COUNTS, *_STRUCTURE, *_FIELD_COUNTS,
                            *('cache_' + reason for reason in REASONS)), 0)
    result['original_targets'] = len(historical)
    result['qualification_not_run'] = 1
    budget = {'used': 0}
    current = {}
    ids = list(historical)
    for offset in range(0, len(ids), 400):
        batch = ids[offset:offset + 400]
        reference = "CASE WHEN typeof([40006])='integer' THEN [40006] END" if '40006' in columns else 'NULL'
        sql = ('SELECT ' + _META + ',typeof([40800]),' + reference + ',' + _UID_SIZE + ' FROM group_msg_table '
               'WHERE [40021] IN (?,?) AND [40001] IN (' + ','.join('?' for _ in batch) + ')')
        for row in _rows(db, sql, (str(group), int(group), *batch), budget):
            if row[0] in current:
                source.fail('IDENTITY_AMBIGUOUS')
            current[row[0]] = row
    targets = []
    for ident, expected in historical.items():
        row = current.get(ident)
        if row is None:
            result['target_not_found'] += 1
            continue
        if not _valid_expected(expected) or not _group_ok(row, group) or source._identity(row) != expected:
            result['target_identity_conflict'] += 1
            continue
        if row[8] != 'null':
            result['target_not_null'] += 1
            continue
        result['current_null_targets'] += 1
        result['primary_missing_targets'] += 1
        result['reference_id_unavailable_targets'] += int(type(row[9]) is not int)
        if type(row[1]) is not int or row[1] <= 0:
            result['target_sequence_invalid'] += 1
            continue
        targets.append((row, expected, _partition(row[4])))
    # 40850 is not indexed. Scan the authorized partitions ONCE, then join
    # metadata in memory before any per-target uniqueness or payload query.
    partitions = tuple(dict.fromkeys((kind, row[4]) for row, _, kind in targets))
    if len(partitions) > 32:
        source.fail('SOURCE_MAPPING_UNCONFIRMED')
    by_sequence = {}
    for row, _, kind in targets:
        by_sequence.setdefault((kind, row[4], row[1]), []).append(row[0])
    host_map = {}
    if partitions:
        partition_sql = ' OR '.join('(typeof([40027])=? AND [40027]=?)' for _ in partitions)
        params = (str(group), int(group), *(value for pair in partitions for value in pair), start, end)
        sql = ('SELECT ' + _META + ',typeof([40800]),length([40800]),typeof([40900]),'
               'length([40900]),[40850],' + _UID_SIZE + ' FROM group_msg_table '
               'WHERE [40021] IN (?,?) AND (' + partition_sql + ') '
               'AND [40050]>=? AND [40050]<=? AND typeof([40850])=\'integer\' AND [40850]>0')
        for host in _rows(db, sql, params, budget):
            if not _group_ok(host, group):
                source.fail('GROUP_MAPPING_CONFLICT')
            result['host_metadata_rows'] += 1
            key = (_partition(host[4]), host[4], host[12])
            for ident in by_sequence.get(key, ()):
                host_map.setdefault(ident, []).append(host)
    seen_hosts = set()
    total = 0
    for target, expected, kind in targets:
        hosts = host_map.get(target[0], ())
        if not hosts:
            result['target_sequence_not_checked'] += 1
            continue
        result['targets_with_hosts'] += 1
        result['multiple_host_targets'] += int(len(hosts) > 1)
        # Only targets with candidate hosts require the indexed sequence
        # check. Include all times/types so gray tips cannot masquerade as a
        # unique message merely because the original missing subset is unique.
        sequence_scope = ('[40021] IN (?,?) AND typeof([40027])=? AND [40027]=? '
                          'AND typeof([40003])=\'integer\' AND [40003]=?')
        sequence_params = (str(group), int(group), kind, target[4], target[1])
        matches = _rows(db, 'SELECT ' + _META + ',' + _UID_SIZE +
                        ' FROM group_msg_table WHERE ' + sequence_scope, sequence_params, budget)
        if len(matches) != 1 or matches[0][0] != target[0] or not _group_ok(matches[0], group):
            result['target_sequence_ambiguous'] += 1
            continue
        result['target_sequence_unique'] += 1
        scope = ('[40021] IN (?,?) AND typeof([40027])=? AND [40027]=? '
                 'AND typeof([40850])=\'integer\' AND [40850]=? '
                 'AND [40050]>=? AND [40050]<=?')
        params = (str(group), int(group), kind, target[4], target[1], start, end)
        matching_metadata_hosts = 0
        for host in hosts:
            if not _group_ok(host, group) or (type(host[4]) is not type(target[4])) or host[4] != target[4]:
                source.fail('GROUP_MAPPING_CONFLICT')
            if host[0] in seen_hosts:
                source.fail('IDENTITY_AMBIGUOUS')
            seen_hosts.add(host[0])
            if len(seen_hosts) > MAX_ROWS:
                source.fail('ROW_LIMIT')
            result['candidate_hosts'] += 1
            for label, storage, size in (('body',host[8],host[9]), ('cache',host[10],host[11])):
                result['host_' + label + '_nonblob'] += int(storage != 'blob')
                result['host_' + label + '_over_limit'] += int(storage == 'blob' and size > MAX_BYTES)
            cost = sum(size for storage, size in ((host[8],host[9]),(host[10],host[11]))
                       if storage == 'blob' and type(size) is int and size <= MAX_BYTES)
            if budget['used'] + cost > MAX_TOTAL_BYTES:
                source.fail('TEXT_LIMIT')
            # Reuse the full candidate scope when loading bytes, after budget
            # admission, so an ID collision cannot widen the selected source.
            raw = _rows(db, 'SELECT CASE WHEN typeof([40800])=\'blob\' AND length([40800])<=65536 THEN [40800] END,'
                        'CASE WHEN typeof([40900])=\'blob\' AND length([40900])<=65536 THEN [40900] END '
                        'FROM group_msg_table WHERE ' + scope + ' AND [40001]=?', (*params,host[0]))
            if len(raw) != 1:
                source.fail('IDENTITY_AMBIGUOUS')
            body, cache = raw[0]
            total += sum(len(value) for value in raw[0] if type(value) is bytes)
            budget['used'] += sum(len(value) for value in raw[0] if type(value) is bytes)
            if budget['used'] > MAX_TOTAL_BYTES:
                source.fail('TEXT_LIMIT')
            structure = inspect_blob(body, expected, reference_id=target[9])
            for key, value in structure.items():
                result[key] += value
            matching_metadata_hosts += int(structure['complete_reference_metadata_elements'] == 1)
            if len(hosts) == 1:
                projection = project_quote(body, expected, target[9])
                if projection.text is not None:
                    result['bound_quote_projection_rows'] += 1
                    result['bound_quote_projection_nonempty_rows'] += int(bool(projection.text))
                    result['bound_quote_projection_characters_total'] += len(projection.text)
                del projection
            cached = find_cached_body(cache, expected)
            result['cache_' + cached.reason] += 1
            del cached, body, cache, raw
        result['unique_host_metadata_targets'] += int(len(hosts) == 1 and matching_metadata_hosts == 1)
    result['payload_bytes_read'] = total
    return result


def run(owned):
    """Reuse already-approved account/group and historical identity anchors."""
    if owned.approved_group is None or owned.historical_nulls is None:
        source.fail('SOURCE_MAPPING_UNCONFIRMED')
    try:
        with source.legacy.reader.native_stderr_suppressed():
            with owned.connect('group_info.db') as groups:
                group = source.legacy.qualification.metadata.resolve_group(groups, owned.scope)
                if str(group) != str(owned.approved_group):
                    source.fail('GROUP_MAPPING_CONFLICT')
            with owned.connect('nt_msg.db') as db:
                db.execute('BEGIN')
                try:
                    return diagnose(db, group, owned.historical_nulls,
                                    owned.scope['end_epoch_seconds'] - 7 * 86400, int(time.time()))
                finally:
                    if db.in_transaction:
                        db.execute('ROLLBACK')
    except source.OnlineError:
        raise
    except Exception:
        raise source.OnlineError('QUOTE_PROBE_FAILED') from None
