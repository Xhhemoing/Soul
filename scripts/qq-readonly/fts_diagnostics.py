"""One-time metadata-only mapping check for already-authorized message IDs.

No search text, filename, MATCH, token, account enumeration or source write.
This is an observation helper, not an admission gate for the online reader.
"""
import fts_projection as fts


def metadata_presence(conn,targets):
    if not fts._schema_available(conn) or any(not fts._valid_target(key,value) for key,value in targets.items()):
        raise ValueError('FTS_METADATA_UNAVAILABLE')
    keys=('target_rows','found_target_rows','not_found_target_rows','duplicate_target_rows',
          'fully_matching_metadata_rows','peer_mismatch_rows','partition_value_mismatch_rows',
          'partition_type_only_mismatch_rows','seq_mismatch_rows','sender_mismatch_rows',
          'time_mismatch_rows','chat_type_mismatch_rows')
    counts=dict.fromkeys(keys,0);counts['target_rows']=len(targets)
    observed={};budget=fts._Budget();ids=list(targets)
    for start in range(0,len(ids),fts.BATCH_SIZE):
        batch=ids[start:start+fts.BATCH_SIZE]
        sql='SELECT '+fts._metadata_columns()+' FROM group_msg_fts WHERE "40001" IN ('+','.join('?' for _ in batch)+') LIMIT 100001'
        for row in conn.execute(sql,batch):
            budget.observe(row)
            observed.setdefault(row[0],[]).append(row)
    for key,expected in targets.items():
        rows=observed.get(key,[])
        if not rows:
            counts['not_found_target_rows']+=1;continue
        counts['found_target_rows']+=1
        if len(rows)!=1:
            counts['duplicate_target_rows']+=1;continue
        row=rows[0]
        if fts._identity_reason(row,expected) is None:
            counts['fully_matching_metadata_rows']+=1
        try:uid=row[4].decode('utf-8',errors='strict')
        except (AttributeError,UnicodeError):uid=None
        try:peer=row[6].decode('utf-8',errors='strict')
        except (AttributeError,UnicodeError):peer=None
        counts['peer_mismatch_rows']+=int(peer!=expected['peer'])
        if row[7]!=expected['partition'] or type(row[7]) is not type(expected['partition']):
            label='partition_type_only_mismatch_rows' if str(row[7])==str(expected['partition']) else 'partition_value_mismatch_rows'
            counts[label]+=1
        counts['seq_mismatch_rows']+=int(row[1]!=expected['seq'] or type(row[1]) is not int)
        counts['sender_mismatch_rows']+=int(uid!=expected['sender_uid'])
        counts['time_mismatch_rows']+=int(row[8]!=expected['time'] or type(row[8]) is not int)
        counts['chat_type_mismatch_rows']+=int(row[2]!=2 or type(row[2]) is not int)
    return counts
