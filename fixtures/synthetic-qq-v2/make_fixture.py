"""DS-009 invented QQ rows. Databases and private JSONL are temporary only."""
import json
from pathlib import Path
import sqlite3
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'scripts' / 'qq-readonly'))
import export_jsonl

T0 = 1761300000
GROUP = 900009
SELF = '10001'


def field(number, value):
    def varint(integer):
        result = bytearray()
        while integer > 127:
            result.append((integer & 127) | 128)
            integer >>= 7
        return bytes(result + bytes([integer]))
    wire = 2 if type(value) is bytes else 0
    return varint((number << 3) | wire) + (varint(len(value)) + value if wire else varint(value))


def segment(kind, *parts):
    return field(40800, field(45002, kind) + b''.join(parts))


def text(value):
    return segment(1, field(45101, value.encode('utf-8')))


def quote(row, *, variant='target'):
    # 47416 references 40006, deliberately NOT the local primary key 40001.
    parts = [field(47416, row[0] if variant == 'wrong_id' else row[10]),
             field(47402, row[1] + int(variant == 'bad_seq')),
             field(47404, row[7] + int(variant == 'bad_time')),
             field(40020, b'wrong' if variant == 'bad_uid' else row[2].encode('utf-8')),
             field(40021, str(GROUP + int(variant == 'bad_peer')).encode('utf-8'))]
    if variant == 'bad_author':
        parts.append(field(47403, row[6] + 1))
    if variant == 'duplicate':
        parts.append(field(47416, row[10]))
    if variant == 'unknown':
        parts.append(field(49999, 1))
    return segment(7, *parts)


def build(directory, variant='target'):
    directory = Path(directory)
    path = directory / 'source.db'
    def row(ident, uid, when, body, host=0):
        uin = {'alice': 20002, 'bob': 30003, 'owner': 10001, 'carol': 40004}[uid]
        return (ident, ident + 100, uid, GROUP, 2, GROUP, uin, T0 + when, host, body, ident + 9000)
    rows = [row(1, 'carol', 0, text('invented early')),
            row(2, 'bob', 10, text('invented other')),
            row(3, 'alice', 20, None),
            row(4, 'alice', 30, text('invented target a')),
            row(5, 'alice', 40, text('invented target b')),
            row(6, 'bob', 45, segment(6)),
            row(7, 'bob', 50, segment(7)),
            row(8, 'owner', 60, text('invented reference a')),
            row(9, 'owner', 70, text('invented reference b') + segment(6)),
            row(10, 'carol', 80, text('invented later'))]
    selected = {'target': 4, 'c12_other': 2, 'earlier_export': 1,
                'excluded': 3, 'wrong_id': 4, 'ambiguous': 4, 'cross_partition': 4}.get(variant, 4)
    target = rows[selected - 1]
    host = list(rows[7])
    host[8] = target[1]
    host[9] = quote(target, variant=variant) + text('invented reference a')
    if variant == 'multiple_quotes':
        host[9] += quote(target)
    if variant == 'bad_host_seq':
        host[8] += 1
    if variant == 'missing_seq':
        host[8] = 0
    if variant == 'cross_partition':
        host[4] = '2'
    rows[7] = tuple(host)
    if variant == 'ambiguous':
        duplicate = list(row(11, 'alice', -10, text('invented ambiguity')))
        duplicate[1] = target[1]
        rows.append(tuple(duplicate))
    if variant == 'foreign_group_same_seq':
        foreign = list(row(11, 'alice', -10, text('invented foreign group')))
        foreign[1], foreign[3], foreign[5] = target[1], GROUP + 1, GROUP + 1
        rows.append(tuple(foreign))
    if variant == 'future_reference_quote':
        later = row(11, 'bob', 65, text('invented after reference start'))
        rows.append(later)
        host = list(rows[8])
        host[8], host[9] = later[1], quote(later) + text('invented reference b')
        rows[8] = tuple(host)
    if variant == 'other_partition':
        unrelated = list(row(12, 'alice', 35, None))
        unrelated[4] = 3
        rows.append(tuple(unrelated))
    if variant == 'before_window':
        previous = row(11, 'alice', -10, None)
        rows.append(previous)
        host = list(rows[7])
        host[8], host[9] = previous[1], quote(previous) + text('invented reference a')
        rows[7] = tuple(host)
    db = sqlite3.connect(path)
    try:
        partition_schema = '[40027] TEXT' if variant == 'affinity_text' else '[40027]'
        db.execute('CREATE TABLE group_msg_table ([40001] INTEGER PRIMARY KEY,[40003],[40020],'
                   '[40021],' + partition_schema + ',[40030],[40033],[40050],[40850],[40800],[40006])')
        db.executemany('INSERT INTO group_msg_table VALUES (?,?,?,?,?,?,?,?,?,?,?)', rows)
        db.commit()
    finally:
        db.close()
    records = [{'kind': 'group', 'msg_id': r[0], 'sender_uid': r[2], 'peer': r[3],
                'sender_uin': r[6], 'time': r[7], 'body_type': 'null' if r[9] is None else 'blob',
                'body': r[9], 'body_length': len(r[9]) if r[9] else None} for r in rows]
    lines, _ = export_jsonl.convert(records, SELF, T0 + 100)
    exported = [json.loads(line) for line in lines[1:]]
    exported.sort(key=lambda r: (r['occurred_at'], r['conversation_id'], r['id']))
    def anonymous(index):
        result = ''
        while True:
            result = chr(97 + index % 26) + result
            index = index // 26 - 1
            if index < 0:
                return 'm_' + result
    ids = {r['id']: anonymous(index) for index, r in enumerate(exported)}
    replay = {'case_id': 'reply-1', 'track': 'reply', 'contact_id': 'c_a', 'as_of': T0 + 60,
              'context': [
                  {'sender_id': 'qq:uid:bob', 'is_owner': False, 'timestamp': T0 + 10,
                   'last_timestamp': T0 + 10, 'message_ids': [ids['2']], 'text': 'ignored'},
                  {'sender_id': 'qq:uid:alice', 'is_owner': False, 'timestamp': T0 + 30,
                   'last_timestamp': T0 + 40, 'message_ids': [ids['4'], ids['5']], 'text': 'ignored'}],
              'reference': 'ignored', 'reference_ids': [ids['8'], ids['9']]}
    export_path, replay_path = directory / 'export.jsonl', directory / 'replay.jsonl'
    export_path.write_text(''.join(lines), encoding='utf-8')
    replay_path.write_text(json.dumps(replay) + '\n', encoding='utf-8')
    return path, export_path, replay_path
