"""Bounded recent-sequence metadata observation, not a creation/write trace."""
import time
import online_source as source
import missing_metadata


def transitions(previous,current,counts,seen=None):
    seen=set(previous) if seen is None else seen
    for ident,row in current.items():
        old=previous.get(ident)
        if old is None and ident not in seen:
            counts['newly_observed_rows']+=1
            counts['newly_observed_null_rows']+=int(row[1]=='null')
            counts['newly_observed_blob_rows']+=int(row[1]=='blob')
            counts['newly_observed_type1_null_rows']+=int(row[1]=='null' and row[2]==1)
        elif old is not None:
            counts['null_to_blob_events']+=int(old[1]=='null' and row[1]=='blob')
            counts['blob_to_null_events']+=int(old[1]=='blob' and row[1]=='null')
            counts['type_change_events']+=int(old[2]!=row[2])
    counts['not_returned_in_next_poll_events']+=len(previous.keys()-current.keys())
    seen.update(current)


def run(owned,duration=60,interval=5):
    if not 0<duration<=60 or not 1<=interval<=10:raise ValueError('INVALID_OBSERVATION')
    group=owned.approved_group;historical=owned.historical_nulls
    if group is None or historical is None:source.fail('SOURCE_MAPPING_UNCONFIRMED')
    with owned.connect('nt_msg.db') as db:
        columns=missing_metadata._columns(db);rows=[];ids=list(historical)
        for offset in range(0,len(ids),400):
            rows.extend(missing_metadata._select(db,columns,group,ids=ids[offset:offset+400]))
        parts=tuple({row[4] for row in rows})
        if not parts or len(parts)>32:source.fail('SOURCE_MAPPING_UNCONFIRMED')
        seed=db.execute('SELECT max([40003]) FROM group_msg_table WHERE [40021] IN (?,?) AND [40027] IN ('+','.join('?' for _ in parts)+')',
                        (str(group),int(group),*parts)).fetchone()[0]
        if type(seed) is not int:source.fail('SCHEMA_UNCONFIRMED')
        seed=max(0,seed-128)
    # Sequence floor is fixed. Late/older/out-of-order records below it are not
    # observed, and a newly observed ID is never called an inserted/new message.
    counts=dict.fromkeys(('samples','initial_rows','newly_observed_rows','newly_observed_null_rows',
        'newly_observed_blob_rows','newly_observed_type1_null_rows','null_to_blob_events','blob_to_null_events',
        'type_change_events','not_returned_in_next_poll_events'),0)
    previous=None;seen=set();started=time.monotonic();deadline=started+duration
    while True:
        if counts['samples'] and time.monotonic()>=deadline:break
        with owned.connect('group_info.db') as groups:
            if str(source.legacy.qualification.metadata.resolve_group(groups,owned.scope))!=str(group):source.fail('GROUP_MAPPING_CONFLICT')
        current={}
        with owned.connect('nt_msg.db') as db:
            db.execute('BEGIN')
            try:
                sql='SELECT [40001],typeof([40800]),CASE WHEN typeof([40011])=\'integer\' AND [40011] BETWEEN 0 AND 255 THEN [40011] ELSE -1 END,[40030] FROM group_msg_table WHERE [40021] IN (?,?) AND [40027] IN ('+','.join('?' for _ in parts)+') AND [40003]>=? LIMIT 1001'
                for row in db.execute(sql,(str(group),int(group),*parts,seed)):
                    if len(current)>=1000:source.fail('ROW_LIMIT')
                    if row[3] not in (None,0,'0',group,str(group),int(group)):source.fail('GROUP_MAPPING_CONFLICT')
                    current[row[0]]=row[:3]
            finally:db.execute('ROLLBACK')
        counts['samples']+=1
        if previous is None:
            counts['initial_rows']=len(current);seen.update(current)
        else:transitions(previous,current,counts,seen)
        previous=current
        if time.monotonic()>=deadline:break
        time.sleep(min(interval,max(0,deadline-time.monotonic())))
    previous.clear()
    seen.clear()
    counts['elapsed_ms']=round((time.monotonic()-started)*1000)
    counts['duration_overrun_ms']=max(0,counts['elapsed_ms']-round(duration*1000))
    return counts
