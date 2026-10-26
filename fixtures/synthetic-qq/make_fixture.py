"""Build DS-001: a small synthetic QQNT-shaped SQLite file.

Every value here is invented. No QQ client, account, database or message was
read to produce it. Usage: python -I make_fixture.py <new .db path>
The path must not exist; the file is a plain (unencrypted) SQLite database.
"""
from pathlib import Path
import sqlite3
import sys

SELF_UIN = '10001'
SELF_UID = 'u_synthetic_self'
ALICE = 'u_synthetic_alice'
BOB = 'u_synthetic_bob'
CAROL = 'u_synthetic_carol'
GROUP = 900001
EXPORTED_AT = 1761393600  # 2025-10-25T12:00:00Z
T0 = 1761300000  # 2025-10-24T10:00:00Z


def varint(value):
    out = bytearray()
    while value > 127:
        out.append((value & 127) | 128)
        value >>= 7
    return bytes(out + bytes([value]))


def field(number, value):
    wire = 2 if isinstance(value, bytes) else 0
    return varint((number << 3) | wire) + (varint(len(value)) + value if wire else varint(value))


def segment(kind, *extra):
    return field(40800, field(45002, kind) + b''.join(extra))


def text(value):
    return segment(1, field(45101, value.encode('utf-8')))


def image():
    return segment(2, field(45003, 1))


def quote(author_uid, quoted_time):
    return segment(7, field(47404, quoted_time), field(47703, author_uid.encode('utf-8')))


def gray_tip():
    return segment(8, field(48214, b'<gray-tip synthetic="recall"/>'))


SCHEMA = ('([40001] INTEGER PRIMARY KEY,[40003],[40020],[40021],[40027],[40030],'
          '[40033],[40050],[40850],[40800])')

# (msg id, seq, sender uid, peer/group, sender uin, time, body)
C2C_ROWS = (
    (7001, 1, SELF_UID, ALICE, 10001, T0, text('明天下午三点见 🙂')),
    (7002, 2, ALICE, ALICE, 20002, T0 + 60, text('好的！不见不散 👍')),
    (7003, 3, ALICE, ALICE, 20002, T0 + 120, image()),  # image only
    (7004, 4, SELF_UID, ALICE, 10001, T0 + 180, gray_tip()),  # recalled -> gray tip
    (7005, 5, ALICE, ALICE, 20002, T0 + 240, None),  # NULL body
    (7006, 6, SELF_UID, ALICE, 10001, T0 + 300, text('第一行\n第二行 "引号" \\ 反斜杠')),
)
GROUP_ROWS = (
    (8001, 11, BOB, GROUP, 30003, T0 + 3600, text('大家晚上好 🌙')),
    (8002, 12, SELF_UID, GROUP, 10001, T0 + 3660, text('周末一起去爬山吗？')),
    (8003, 13, CAROL, GROUP, 40004, T0 + 3720,
     quote(SELF_UID, T0 + 3660) + text('我也去 ⛰️ 算我一个')),  # quote reply
    (8004, 14, BOB, GROUP, 30003, 'not-a-time', text('合成坏时间行')),  # bad time (text)
    (8005, 15, CAROL, GROUP, 40004, T0 + 3780, text('看这张照片') + image()),  # text + image
    (8006, 16, BOB, GROUP, 30003, None, text('合成缺时间行')),  # bad time (NULL)
)


def build(path):
    path = Path(path)
    if path.exists():
        raise SystemExit('refusing to overwrite an existing file')
    db = sqlite3.connect(path, isolation_level=None)
    try:
        db.execute('BEGIN')
        for table, rows, partition in (('c2c_msg_table', C2C_ROWS, 1), ('group_msg_table', GROUP_ROWS, 2)):
            db.execute(f'CREATE TABLE {table} {SCHEMA}')
            for ident, seq, uid, peer, uin, when, body in rows:
                group = peer if table == 'group_msg_table' else 0
                db.execute(f'INSERT INTO {table} VALUES (?,?,?,?,?,?,?,?,?,?)',
                           (ident, seq, uid, peer, partition, group, uin, when, 0, body))
        db.execute('COMMIT')
    finally:
        db.close()
    return path


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('usage: make_fixture.py <new .db path>')
    build(sys.argv[1])
