"""Map QQNT message rows to `soul-import-v1` JSONL (D117 sidecar output).

Scope: an already-opened SQLite connection (a plain synthetic DB, or a source
the caller has already opened read-only). This module never handles a key,
never opens QQ, never writes the source and has no network code. The output
is the only file it writes, and only to a path that does not exist yet.

Row columns follow the same QQNT layout `online_source._select_rows` reads:
40001 local msg id (INTEGER PRIMARY KEY), 40020 sender uid, 40021 peer uid
(c2c) or group code (group), 40033 sender uin, 40050 Unix seconds, 40800 body.
Bodies go through the unchanged `storage_diagnostics`/`message_coverage`
decoders, so only direct type-1 text (45101) ever becomes message text.

`soul-import-v1` carries exactly: id, occurred_at, sender_scope,
conversation_id, sender_id, text. It has no reply/quote field and no way to
mark text as a placeholder, so quote references are dropped (counted) and
media-only rows are excluded (counted) instead of emitting "[图片]" text that
would be indistinguishable from something the person typed. Nothing is
zero-filled: a row without a valid time, sender or body is excluded and
counted. The summary holds fixed counters only — no text, names, IDs.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile

sys.dont_write_bytecode = True
from storage_diagnostics import diagnose_storage

MAX_BODY_BYTES = 64 * 1024
# 0001-01-01 is representable but never a real QQ instant; 0 is QQ's own
# "no time" sentinel. Upper bound keeps a four-digit year (soul-import-v1).
MIN_EPOCH, MAX_EPOCH = 1, 253402300799
TABLES = (('c2c_msg_table', 'c2c'), ('group_msg_table', 'group'))
REQUIRED_COLUMNS = {'40001', '40020', '40021', '40033', '40050', '40800'}
# nt_msg_db_util 40800 element types: image, file, voice, video, face, market face.
MEDIA_TYPES = frozenset((2, 3, 4, 5, 6, 11))
GRAY_TIP = 8
QUOTE = 7
EXCLUDED_REASONS = (
    'missing_conversation', 'missing_id', 'missing_sender', 'bad_time', 'null_body', 'body_over_limit',
    'undecoded_body', 'gray_tip_or_recalled', 'media_only', 'non_text_other',
    'group_shape_unrepresentable',
)
PARTIAL_REASONS = ('dropped_non_text_elements', 'dropped_quote_reference', 'dropped_unknown_fields')
MESSAGE_KEYS = ('type', 'id', 'occurred_at', 'sender_scope', 'conversation_id', 'sender_id', 'text')


class ExportError(Exception):
    """Fixed codes only; never carries a value read from the source."""


def _text_id(value):
    if type(value) is bytes:
        try:
            value = value.decode('utf-8', errors='strict')
        except UnicodeError:
            return None
    if type(value) is int and value > 0:
        return str(value)
    if type(value) is str and value and value.strip() == value and value.isprintable():
        return value
    return None


def _instant(value):
    # Only an integer Unix second is a QQ time. Text/real/NULL is reported,
    # never coerced, and never replaced by the export time.
    if type(value) is not int or not MIN_EPOCH <= value <= MAX_EPOCH:
        return None
    return datetime.fromtimestamp(value, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _account_id(value):
    ident = _text_id(value)
    if ident is None or not ident.isascii() or not ident.isdecimal() or int(ident) <= 0:
        return None
    return str(int(ident))


def map_record(record, self_uin):
    """One normalized QQ row -> (message dict | None, excluded reason | None, partial reasons).

    `record` keys: kind ('c2c'|'group'), msg_id, peer, sender_uid, sender_uin,
    time, body_type (SQLite typeof), body (bytes | None, already size-bounded),
    body_length.
    """
    peer = _text_id(record['peer'])
    if peer is None:
        return None, 'missing_conversation', ()
    msg_id = record['msg_id']
    if type(msg_id) is not int or msg_id <= 0:
        return None, 'missing_id', ()
    sender = _text_id(record['sender_uid'])
    sender_uin = _account_id(record['sender_uin'])
    if sender is None or sender_uin is None:
        return None, 'missing_sender', ()
    occurred_at = _instant(record['time'])
    if occurred_at is None:
        return None, 'bad_time', ()
    if record['body_type'] == 'null':
        return None, 'null_body', ()
    if record['body'] is None and type(record['body_length']) is int and record['body_length'] > MAX_BODY_BYTES:
        return None, 'body_over_limit', ()
    diagnostic = diagnose_storage(record['body_type'], record['body'])
    result = diagnostic.projected_result
    if diagnostic.reason == 'blob_over_limit':
        return None, 'body_over_limit', ()
    if result is None:
        return None, 'undecoded_body', ()
    types = [element.content_type for element in result.elements]
    if GRAY_TIP in types:
        # QQNT replaces a recalled message with a gray tip; other system tips
        # share the type. Neither is something the sender wrote.
        return None, 'gray_tip_or_recalled', ()
    if not result.direct_text:
        if types and all(kind in MEDIA_TYPES for kind in types):
            return None, 'media_only', ()
        return None, 'non_text_other', ()
    partial = []
    if any(kind not in (1, QUOTE) for kind in types):
        partial.append('dropped_non_text_elements')
    if QUOTE in types:
        partial.append('dropped_quote_reference')
    if result.has_unknown_fields:
        partial.append('dropped_unknown_fields')
    scope = 'self' if sender_uin == self_uin else 'third_party'
    message = {
        'type': 'message', 'id': str(msg_id), 'occurred_at': occurred_at, 'sender_scope': scope,
        'conversation_id': f"qq:{record['kind']}:{peer}", 'sender_id': f'qq:uid:{sender}',
        'text': result.direct_text,
    }
    return message, None, tuple(partial)


def header_line(exported_at):
    if _instant(exported_at) is None:
        raise ExportError('INVALID_EXPORTED_AT')
    return {'type': 'header', 'format': 'soul-import-v1', 'version': 1, 'exported_at': _instant(exported_at)}


def dumps(line):
    return json.dumps(line, ensure_ascii=False, separators=(',', ':')) + '\n'


def convert(records, self_uin, exported_at):
    """Pure mapping: records -> (JSONL lines, summary)."""
    self_uin = _account_id(self_uin)
    if self_uin is None:
        raise ExportError('SELF_UNCONFIRMED')
    lines = [dumps(header_line(exported_at))]
    excluded = dict.fromkeys(EXCLUDED_REASONS, 0)
    partial = dict.fromkeys(PARTIAL_REASONS, 0)
    conversations, seen, source_rows = set(), set(), 0
    mapped = []
    for record in records:
        source_rows += 1
        message, reason, notes = map_record(record, self_uin)
        if message is None:
            excluded[reason] += 1
            continue
        key = (message['conversation_id'], message['id'])
        if key in seen:
            raise ExportError('DUPLICATE_SOURCE_KEY')
        seen.add(key)
        mapped.append((message, notes))
    # v1 infers group venues from multiple non-owner senders. Never emit a
    # slice that its production reader would instead classify as direct.
    peers = {}
    scopes = {}
    for message, _ in mapped:
        sender = message['sender_id']
        scope = message['sender_scope']
        if sender in scopes and scopes[sender] != scope:
            raise ExportError('SENDER_SCOPE_CONFLICT')
        scopes[sender] = scope
        if message['sender_scope'] == 'third_party':
            peers.setdefault(message['conversation_id'], set()).add(message['sender_id'])
    for message, notes in mapped:
        conversation = message['conversation_id']
        if conversation.startswith('qq:group:') and len(peers.get(conversation, ())) < 2:
            excluded['group_shape_unrepresentable'] += 1
            continue
        conversations.add(message['conversation_id'])
        for note in notes:
            partial[note] += 1
        lines.append(dumps(message))
    summary = {
        'kind': 'qq_soul_import_v1_export', 'format': 'soul-import-v1', 'source_rows': source_rows,
        'emitted': len(lines) - 1, 'conversations': len(conversations),
        'excluded_by_reason': excluded, 'emitted_partial': partial,
    }
    if summary['emitted'] + sum(excluded.values()) != source_rows:
        raise ExportError('COUNT_MISMATCH')
    return lines, summary


def read_records(db):
    """Yield normalized rows from c2c and group tables in one read snapshot.

    Absent tables are skipped; a present table without the known columns is
    refused rather than guessed. Order is deterministic per table.
    """
    found = False
    for table, kind in TABLES:
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
        if not exists:
            continue
        columns = {row[1] for row in db.execute(f'PRAGMA table_info("{table}")')}
        if not REQUIRED_COLUMNS.issubset(columns):
            raise ExportError('SCHEMA_UNCONFIRMED')
        found = True
        sql = ('SELECT [40001],[40021],CAST([40020] AS BLOB),[40033],[40050],typeof([40800]),'
               f'CASE WHEN length(CAST([40800] AS BLOB))<={MAX_BODY_BYTES} THEN CAST([40800] AS BLOB) END,'
               f'length(CAST([40800] AS BLOB)) FROM {table} ORDER BY [40021],[40050],[40001]')
        for row in db.execute(sql):
            yield {'kind': kind, 'msg_id': row[0], 'peer': row[1], 'sender_uid': row[2],
                   'sender_uin': row[3], 'time': row[4], 'body_type': row[5], 'body': row[6],
                   'body_length': row[7]}
    if not found:
        raise ExportError('SCHEMA_UNCONFIRMED')


def export(db, self_uin, exported_at):
    own = not db.in_transaction
    if own:
        db.execute('BEGIN')
    try:
        return convert(read_records(db), self_uin, exported_at)
    finally:
        if own and db.in_transaction:
            db.execute('ROLLBACK')


def summary_path(output):
    return output.with_name(output.name + '.summary.json')


def _publish(temp, target):
    # A hard link refuses an existing target atomically on NTFS and POSIX.
    try:
        os.link(temp, target)
    except FileExistsError:
        raise ExportError('OUTPUT_EXISTS') from None
    except OSError:
        raise ExportError('PUBLISH_FAILED') from None


def write_outputs(output, lines, summary):
    output = Path(output)
    sidecar = summary_path(output)
    if output.exists() or sidecar.exists():
        raise ExportError('OUTPUT_EXISTS')
    temps = []
    published = []
    try:
        for target, payload in ((output, ''.join(lines)),
                                (sidecar, json.dumps(summary, ensure_ascii=True, indent=2) + '\n')):
            handle, name = tempfile.mkstemp(prefix='.qq-export-', suffix='.tmp', dir=target.parent)
            temps.append(Path(name))
            with os.fdopen(handle, 'w', encoding='utf-8', newline='\n') as stream:
                stream.write(payload)
        _publish(temps[0], output)
        published.append((temps[0], output))
        _publish(temps[1], sidecar)
        published.append((temps[1], sidecar))
    except Exception:
        for temp, target in reversed(published):
            try:
                if target.exists() and os.path.samefile(temp, target):
                    target.unlink()
            except OSError:
                raise ExportError('ROLLBACK_FAILED') from None
        raise
    finally:
        for temp in temps:
            if temp.exists():
                temp.unlink()


def main(argv=None):
    parser = argparse.ArgumentParser(description='QQ rows -> soul-import-v1 JSONL (plain/synthetic SQLite only).')
    parser.add_argument('--db', required=True, help='plain SQLite file, opened read-only')
    parser.add_argument('--self-uin', required=True, help='the owner account number (40033)')
    parser.add_argument('--out', required=True, help='new JSONL path; refused if it exists')
    parser.add_argument('--exported-at', type=int, help='Unix seconds for the header (default: now)')
    args = parser.parse_args(argv)
    try:
        exported_at = args.exported_at if args.exported_at is not None else int(datetime.now(timezone.utc).timestamp())
        uri = Path(args.db).resolve().as_uri() + '?mode=ro'
        db = sqlite3.connect(uri, uri=True, isolation_level=None)
        try:
            db.execute('PRAGMA query_only=ON')
            lines, summary = export(db, args.self_uin, exported_at)
        finally:
            db.close()
        write_outputs(args.out, lines, summary)
    except ExportError as error:
        sys.stderr.write(f'EXPORT_FAILED {error}\n')
        return 1
    except Exception:
        sys.stderr.write('EXPORT_FAILED READ_FAILED\n')
        return 1
    counts = {key: summary[key] for key in ('source_rows', 'emitted', 'conversations')}
    sys.stderr.write(json.dumps(counts) + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
