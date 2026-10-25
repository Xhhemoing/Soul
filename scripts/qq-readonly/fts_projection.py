"""Bounded exact-identity reads from QQ's ordinary group_msg_fts content table.

Reference: weq-devs/WeQ 57df910da1fa8a1e2d7d2caf8551d2fb5b820468,
docs/database/fts.md and packages/db/src/msg/group_msg_fts.ts. Column41701 is
flattened searchable text, not original40800. It may be flattened or stale.
This module never queries group_msg_fts_fts, MATCH, filename41702, other sources
or tokenizers, and never writes a body back or grants qualification.

Connections and original source identity are supplied by the caller. Every
content query is limited to supplied IDs, chatType2, exact peer and original
partition parameter. Metadata/ID uniqueness is checked before reading text and
checked again with text to reject source changes. Missing rows, unavailable
schema and failed queries remain different outcomes with a closed denominator.
"""
from dataclasses import dataclass, field
import re


MAX_TEXT_BYTES = 64 * 1024
MAX_READ_BYTES = 16 * 1024 * 1024
MAX_READ_ROWS = 100_000
BATCH_SIZE = 200
REASONS = (
    'matched_text_projection', 'target_missing', 'invalid_target',
    'schema_unavailable', 'query_failed', 'identity_missing',
    'identity_mismatch', 'duplicate_id', 'text_missing', 'text_wrong_type',
    'text_empty', 'text_over_limit', 'text_bad_utf8', 'read_limit',
)
_TARGET_KEYS = frozenset(('id', 'seq', 'peer', 'sender_uid', 'time', 'partition'))
_COLUMN_AFFINITIES = {
    '40001': ('INTEGER',), '40003': ('INTEGER',), '40010': ('INTEGER',),
    '40020': ('TEXT',), '40021': ('TEXT',), '40027': ('INTEGER', 'TEXT'),
    '40050': ('INTEGER',), '41701': ('TEXT',),
}


@dataclass(frozen=True, slots=True)
class FtsResult:
    reason: str
    text: str | None = field(default=None, repr=False)


class _Failure(ValueError):
    def __init__(self, reason):
        super().__init__()
        self.reason = reason


class _Budget:
    def __init__(self):
        self.rows = self.bytes = 0

    def observe(self, row):
        self.rows += 1
        self.bytes += sum(len(value) for value in row if type(value) is bytes)
        if self.rows > MAX_READ_ROWS or self.bytes > MAX_READ_BYTES:
            raise _Failure('read_limit')


def _label(value):
    if type(value) is bytes:
        return value.decode('ascii', errors='strict')
    return value if type(value) is str else ''


def _valid_target(key, expected):
    if type(expected) is not dict or expected.keys() != _TARGET_KEYS:
        return False
    for name in ('id', 'seq', 'time'):
        value = expected[name]
        if type(value) is not int or not -(2**63) <= value < 2**63:
            return False
    if expected['id'] != key:
        return False
    for name in ('peer', 'sender_uid', 'partition'):
        value = expected[name]
        if name == 'partition' and type(value) is int:
            if not -(2**63) <= value < 2**63:
                return False
            continue
        if type(value) is not str or not value or len(value) > MAX_TEXT_BYTES:
            return False
        try:
            if len(value.encode('utf-8', errors='strict')) > MAX_TEXT_BYTES:
                return False
        except UnicodeError:
            return False
    return True


def _schema_available(conn):
    found = 0
    for row in conn.execute('SELECT type, sql FROM sqlite_master WHERE name = ?', ('group_msg_fts',)):
        found += 1
        if _label(row[0]) != 'table' or not re.match(r'CREATE\s+TABLE\b', _label(row[1]), re.I):
            return False
    if found != 1:
        return False
    columns = {}
    for row in conn.execute('PRAGMA table_info("group_msg_fts")'):
        name, declared = _label(row[1]), _label(row[2]).upper()
        affinity = 'INTEGER' if 'INT' in declared else 'TEXT' if any(
            token in declared for token in ('CHAR', 'CLOB', 'TEXT')) else 'OTHER'
        columns[name] = affinity
    return all(columns.get(name) in allowed for name, allowed in _COLUMN_AFFINITIES.items())


def _bounded_text(column):
    # column is always a module-owned numeric column literal, never user input.
    return (f'CASE WHEN typeof("{column}") = \'text\' AND '
            f'length(CAST("{column}" AS BLOB)) <= {MAX_TEXT_BYTES} '
            f'THEN CAST("{column}" AS BLOB) ELSE NULL END')


def _metadata_columns():
    return ('"40001", "40003", "40010", typeof("40020"), ' + _bounded_text('40020') +
            ', typeof("40021"), ' + _bounded_text('40021') + ', "40027", "40050"')


def _id_hint(conn):
    """Prefer the existing ID access path, preserving every WHERE predicate.

    No index/statistics is created. NOT INDEXED still permits rowid lookup;
    use it only for a verified INTEGER PRIMARY KEY alias. Other schemas may
    use an existing non-partial unique index on the exact ID column. Unknown
    layouts keep the original query planner behavior.
    """
    try:
        for index in conn.execute('PRAGMA index_list("group_msg_fts")'):
            if len(index)<5 or index[2]!=1 or index[4]!=0:
                continue
            name=index[1].decode('utf-8',errors='strict') if type(index[1]) is bytes else index[1]
            if type(name) is not str or not name or len(name)>1024:
                continue
            quoted='"'+name.replace('"','""')+'"'
            columns=list(conn.execute('PRAGMA index_info('+quoted+')'))
            if len(columns)==1 and _label(columns[0][2])=='40001':
                return ' INDEXED BY '+quoted
        columns=list(conn.execute('PRAGMA table_info("group_msg_fts")'))
        primary=[row for row in columns if row[5]]
        sql=next(iter(conn.execute('SELECT sql FROM sqlite_master WHERE name=?',('group_msg_fts',))))[0]
        if (len(primary)==1 and _label(primary[0][1])=='40001' and
            _label(primary[0][2]).upper()=='INTEGER' and 'WITHOUT ROWID' not in _label(sql).upper()):
            return ' NOT INDEXED'
    except Exception:
        pass
    return ''


def _query(ids, *, text, hint=''):
    columns = _metadata_columns()
    columns += (', typeof("41701"), length(CAST("41701" AS BLOB)), ' + _bounded_text('41701')
                if text else ', COUNT(*)')
    return (f'SELECT {columns} FROM group_msg_fts{hint} WHERE "40010" = 2 AND '
            '"40021" = ? AND "40027" = ? AND "40001" IN (' +
            ','.join('?' for _ in ids) + ')' +
            ('' if text else ' GROUP BY "40001"') + ' LIMIT ?')


def _identity_reason(row, expected):
    if any(row[index] is None for index in (0, 1, 2, 7, 8)) or any(
            _label(row[index]) == 'null' for index in (3, 5)):
        return 'identity_missing'
    if _label(row[3]) != 'text' or _label(row[5]) != 'text':
        return 'identity_mismatch'
    try:
        uid, peer = (row[index].decode('utf-8', errors='strict') for index in (4, 6))
    except (UnicodeError, AttributeError):
        return 'identity_mismatch'
    actual = (row[0], row[1], row[2], uid, peer, row[7], row[8])
    wanted = (expected['id'], expected['seq'], 2, expected['sender_uid'],
              expected['peer'], expected['partition'], expected['time'])
    if any(type(value) is not type(want) or value != want for value, want in zip(actual, wanted)):
        return 'identity_mismatch'
    return None


def _text_result(row):
    kind, size, raw = _label(row[9]), row[10], row[11]
    if kind == 'null':
        return FtsResult('text_missing')
    if kind != 'text':
        return FtsResult('text_wrong_type')
    if type(size) is not int or size < 0:
        raise _Failure('query_failed')
    if size > MAX_TEXT_BYTES:
        return FtsResult('text_over_limit')
    if size == 0:
        return FtsResult('text_empty')
    if type(raw) is not bytes or len(raw) != size:
        raise _Failure('query_failed')
    try:
        text = raw.decode('utf-8', errors='strict')
    except UnicodeError:
        return FtsResult('text_bad_utf8')
    return FtsResult('matched_text_projection', text)


def _summary(results):
    counts = {'window_rows': len(results), **{reason + '_rows': 0 for reason in REASONS}}
    for result in results.values():
        counts[result.reason + '_rows'] += 1
    return counts


def read_fts_projections(conn, targets: dict[int, dict]) -> tuple[dict[int, FtsResult], dict[str, int]]:
    """Read only supplied exact-identity local projections, without bulk fetch.

    The caller must already possess the source metadata and connection access.
    At most200 IDs enter each prepared query; every data row is observed before
    retention under the cumulative100k-row/16MiB raw-byte budget. Schema reads
    are bounded by SQLite's schema limits and never read content values. A read
    failure/limit discards partial successes rather than declaring unread rows
    missing. Nonempty targets retain their denominator on unavailable sources.
    """
    if type(targets) is not dict or any(type(key) is not int for key in targets):
        raise ValueError('invalid FTS targets')
    results = {key: FtsResult('target_missing' if _valid_target(key, expected) else 'invalid_target')
               for key, expected in targets.items()}
    valid = {key: targets[key] for key in targets if results[key].reason != 'invalid_target'}

    def fail(reason):
        for key in valid:
            results[key] = FtsResult(reason)
        return results, _summary(results)

    if not valid:
        return results, _summary(results)
    if len(valid) > MAX_READ_ROWS:
        return fail('read_limit')
    try:
        if not _schema_available(conn):
            return fail('schema_unavailable')
    except Exception:
        # Includes SQLCipher's own exception classes, without importing or
        # exposing its messages, paths, source values or private body text.
        return fail('schema_unavailable')
    scopes = {}
    for key, expected in valid.items():
        scopes.setdefault((expected['peer'], expected['partition']), []).append(key)
    budget = _Budget()
    hint = _id_hint(conn)
    try:
        for (peer, partition), scoped_ids in scopes.items():
            for offset in range(0, len(scoped_ids), BATCH_SIZE):
                ids = scoped_ids[offset:offset + BATCH_SIZE]
                eligible, seen = [], set()
                parameters = (peer, partition, *ids, MAX_READ_ROWS + 1)
                for row in conn.execute(_query(ids, text=False, hint=hint), parameters):
                    budget.observe(row)
                    key, copies = row[0], row[9]
                    if type(key) is not int or key not in ids or key in seen or type(copies) is not int or copies < 1:
                        raise _Failure('query_failed')
                    seen.add(key)
                    if copies > MAX_READ_ROWS:
                        raise _Failure('read_limit')
                    if copies != 1:
                        results[key] = FtsResult('duplicate_id')
                        continue
                    reason = _identity_reason(row, valid[key])
                    if reason:
                        results[key] = FtsResult(reason)
                    else:
                        eligible.append(key)
                if not eligible:
                    continue
                seen.clear()
                parameters = (peer, partition, *eligible, MAX_READ_ROWS - budget.rows + 1)
                for row in conn.execute(_query(eligible, text=True, hint=hint), parameters):
                    budget.observe(row)
                    key = row[0]
                    if type(key) is not int or key not in eligible:
                        raise _Failure('query_failed')
                    if key in seen:
                        results[key] = FtsResult('duplicate_id')
                        continue
                    seen.add(key)
                    reason = _identity_reason(row, valid[key])
                    results[key] = FtsResult(reason) if reason else _text_result(row)
    except _Failure as error:
        return fail(error.reason)
    except Exception:
        return fail('query_failed')
    return results, _summary(results)
