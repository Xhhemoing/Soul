"""Scoped physical-storage/enum observations; no payload bytes or cause guesses.

WeQ57df910 packages/codec/src/proto/msg/40900.ts and row_to_message.ts bind
40011/12/13/41 to msgType/subType/sendType/sendStatus. Those values alone do
not establish recall, deletion, placeholder or successful body storage.
"""
from collections import Counter
import online_source as source

ENUMS=('40011','40012','40013','40041')
PAYLOADS=('40800','40801','40900','40600','40605')
KINDS=('null','blob','text','integer','real')


def _columns(db):
    columns=source.legacy.qualification.metadata.columns(db,'group_msg_table')
    if not {'40001','40003','40020','40021','40027','40030','40033','40050','40800'}.issubset(columns):
        source.fail('SCHEMA_UNCONFIRMED')
    return columns


def _select(db,columns,group,*,ids=None,partitions=None,start=0,end=0):
    bounded_uid='CASE WHEN length(CAST([40020] AS BLOB))<=65536 THEN CAST([40020] AS BLOB) ELSE NULL END'
    selected=['[40001]','[40003]',bounded_uid,'[40021]','[40027]','[40030]','[40033]','[40050]']
    selected.extend(('CASE WHEN typeof(['+column+"])='integer' AND ["+column+'] BETWEEN 0 AND 255 THEN ['+column+
                     "] WHEN typeof(["+column+"])='null' THEN NULL ELSE -1 END")
                    if column in columns else 'NULL' for column in ENUMS)
    for column in PAYLOADS:
        selected.extend(('typeof(['+column+'])','length(CAST(['+column+'] AS BLOB))') if column in columns else ("'absent'",'NULL'))
    sql='SELECT '+','.join(selected)+' FROM group_msg_table WHERE [40021] IN (?,?) '
    params=[str(group),int(group)]
    if ids is not None:
        if not ids or len(ids)>400:
            source.fail('ROW_LIMIT')
        sql+='AND [40001] IN ('+','.join('?' for _ in ids)+') '
        params.extend(ids)
    else:
        if not partitions or len(partitions)>32:
            source.fail('SOURCE_MAPPING_UNCONFIRMED')
        sql+='AND [40027] IN ('+','.join('?' for _ in partitions)+') AND [40050]>=? AND [40050]<=? '
        params.extend((*partitions,start,end))
    sql+='LIMIT 100001'
    rows=[];size=0
    for row in db.execute(sql,params):
        size+=len(row[2] or b'')
        if len(rows)>=100000 or size>16*1024*1024:
            source.fail('ROW_LIMIT')
        if str(row[3])!=str(group) or row[5] not in (None,0,'0',group,str(group),int(group)):
            source.fail('GROUP_MAPPING_CONFLICT')
        rows.append(row)
    return rows


def _aggregate(rows,self_id,old_end,columns):
    result={'rows':len(rows),'owner_rows':0,'author_zero_rows':0,'seq_zero_rows':0,
            'seq_invalid_rows':0,'flags':{},'days':dict.fromkeys(('day_'+str(i)+'_rows' for i in range(8)),0),
            'payloads':{column:{'schema_present':int(column in columns),
                **dict.fromkeys((kind+'_rows' for kind in (*KINDS,'absent','other')),0),
                'nonempty_rows':0,'empty_rows':0,'over_64k_rows':0} for column in PAYLOADS}}
    result['days']['outside_rows']=0
    flags=Counter()
    for row in rows:
        result['owner_rows']+=int(str(row[6])==self_id)
        result['author_zero_rows']+=int(row[6] in (0,'0'))
        result['seq_zero_rows']+=int(type(row[1]) is int and row[1]==0)
        result['seq_invalid_rows']+=int(type(row[1]) is not int or row[1]<0)
        values=row[8:12]
        # Only bounded enum values become labels; IDs/large unknowns never do.
        label=('_'.join('null' if v is None else str(v) for v in values)
               if all(v is None or type(v) is int and 0<=v<=255 for v in values) else 'unclassified')
        flags[label]+=1
        day=(row[7]-(old_end-7*86400))//86400 if type(row[7]) is int else -1
        result['days']['day_'+str(day)+'_rows' if 0<=day<=7 else 'outside_rows']+=1
        for offset,column in enumerate(PAYLOADS):
            kind,length=row[12+offset*2:14+offset*2]
            bucket=result['payloads'][column]
            bucket[(kind if kind in (*KINDS,'absent') else 'other')+'_rows']+=1
            if type(length) is int:
                bucket['nonempty_rows']+=int(length>0)
                bucket['empty_rows']+=int(length==0)
                bucket['over_64k_rows']+=int(length>65536)
    result['flags']=dict(sorted(flags.items()))
    return result


def _linkage(missing,controls):
    def key(row):
        identity=source._identity(row)
        if identity is None:return None
        return (identity['seq'],identity['sender_uid'],identity['peer'],identity['group'],
                identity['author'],identity['time'],type(row[4]).__name__,row[4])
    exact={};sequence={}
    for row in controls:
        identity=source._identity(row)
        if identity is None:continue
        exact.setdefault(key(row),[]).append(row[0])
        sequence.setdefault((identity['seq'],identity['peer'],type(row[4]).__name__,row[4]),[]).append(row)
    counts=dict.fromkeys(('target_rows','unique_full_metadata_sibling_rows','ambiguous_full_metadata_rows',
                         'no_full_metadata_sibling_rows','distinct_sibling_rows','sequence_candidate_rows'),0)
    counts['target_rows']=len(missing);siblings=set()
    for row in missing:
        identity=source._identity(row);candidates=exact.get(key(row),[]) if identity is not None else []
        if len(candidates)==1:
            counts['unique_full_metadata_sibling_rows']+=1;siblings.add(candidates[0])
        elif candidates:counts['ambiguous_full_metadata_rows']+=1
        else:counts['no_full_metadata_sibling_rows']+=1
        if identity is not None:
            counts['sequence_candidate_rows']+=int(bool(sequence.get(
                (identity['seq'],identity['peer'],type(row[4]).__name__,row[4]))))
    counts['distinct_sibling_rows']=len(siblings)
    return counts


def diagnose(db,group,self_id,old_end,historical):
    """Caller supplies one readonly committed transaction and approved anchors."""
    columns=_columns(db);current={};partitions=set();ids=list(historical)
    for start in range(0,len(ids),400):
        current.update((row[0],row) for row in _select(db,columns,group,ids=ids[start:start+400]))
    comparison=dict.fromkeys(('original_rows','same_identity_still_null_rows','same_identity_nonnull_rows',
                             'identity_conflict_rows','not_found_rows'),0)
    comparison['original_rows']=len(historical);missing=[]
    for key,identity in historical.items():
        row=current.get(key)
        if row is None:
            comparison['not_found_rows']+=1
        elif identity is None or source._identity(row)!=identity:
            comparison['identity_conflict_rows']+=1
        else:
            partitions.add(row[4])
            label='same_identity_still_null_rows' if row[12]=='null' else 'same_identity_nonnull_rows'
            comparison[label]+=1
            if row[12]=='null':missing.append(row)
    # Controls need not have type1 or be textual: they are same-period rows
    # whose primary SQL value is BLOB, sufficient for storage/enum contrast.
    controls=[]
    if partitions:
        controls=[row for row in _select(db,columns,group,partitions=tuple(partitions),
                  start=old_end-7*86400,end=old_end) if row[12]=='blob' and row[0] not in historical]
    return {'cause':'not_inferred','comparison':comparison,'enum_columns':list(ENUMS),
            'linkage':_linkage(missing,controls),
            'missing':_aggregate(missing,self_id,old_end,columns),
            'controls':_aggregate(controls,self_id,old_end,columns)}


def local_sources(db,group,historical):
    """Schema-only alternatives and exact-group recent-preview ID overlap.

    The recent table uses 40021/40010, not main-table partition40027. Never
    select40051 bytes: even a matching preview would require a separate
    projection validation, not be a restored40800.
    """
    result=dict.fromkeys(('candidate_group_tables','candidate_group_body_tables',
        'recent_table_present','recent_schema_ready','recent_rows',
        'recent_original_id_matches','recent_nonempty_projection_rows'),0)
    result.update(recent_state='absent',recent_original_id_matches=None,recent_nonempty_projection_rows=None)
    tables=[]
    for row in db.execute("SELECT name FROM sqlite_master WHERE type='table' LIMIT 1001"):
        name=row[0]
        if isinstance(name,str):tables.append(name)
    if len(tables)>1000:source.fail('SCHEMA_UNCONFIRMED')
    for name in tables:
        if not name.startswith('group_msg') or any(c not in 'abcdefghijklmnopqrstuvwxyz_0123456789' for c in name):continue
        result['candidate_group_tables']+=1
        columns=source.legacy.qualification.metadata.columns(db,name)
        result['candidate_group_body_tables']+=int({'40001','40021','40800'}.issubset(columns))
    if 'recent_contact_v3_table' not in tables:return result
    result['recent_table_present']=1
    result['recent_state']='schema_unavailable'
    columns=source.legacy.qualification.metadata.columns(db,'recent_contact_v3_table')
    if not {'40001','40003','40010','40021','40050','40051'}.issubset(columns):return result
    result['recent_schema_ready']=1
    rows=list(db.execute('SELECT [40001],[40003],[40050],typeof([40051]),length(CAST([40051] AS BLOB)) '
        'FROM recent_contact_v3_table WHERE [40010]=2 AND [40021] IN (?,?) LIMIT 2',(str(group),int(group))))
    result['recent_rows']=len(rows)
    if len(rows)>1:
        result['recent_state']='ambiguous'
        return result
    result['recent_state']='checked'
    result['recent_original_id_matches']=sum(int(row[0] in historical) for row in rows)
    result['recent_nonempty_projection_rows']=sum(int(row[3] in ('blob','text') and type(row[4]) is int and row[4]>0) for row in rows)
    return result


def run(owned,*,source_only=False):
    """Bind original/current group before any scoped metadata query."""
    with source.legacy.reader.native_stderr_suppressed():
        owned.stage='bind_original_group'
        work=source.legacy.reader.inside(source.Path(owned.scope['work_dir']),source.ROOT)
        with source.contextlib.closing(source.legacy.reader.open_readonly(work/'group_info.db',owned._key,owned.api)) as db:
            approved=source.legacy.qualification.metadata.resolve_group(db,owned.scope)
        owned.stage='verify_current_group'
        with owned.connect('group_info.db') as db:
            group=source.legacy.qualification.metadata.resolve_group(db,owned.scope)
            if str(group)!=str(approved):source.fail('GROUP_MAPPING_CONFLICT')
        owned.stage='read_original_nulls'
        historical=owned.read_historical_nulls(group)
        owned.stage='read_current_window'
        with owned.connect('nt_msg.db') as db:
            db.execute('BEGIN')
            try:
                return (local_sources(db,group,historical) if source_only else
                        diagnose(db,group,owned.scope['self_account_id'],owned.scope['end_epoch_seconds'],historical))
            finally:db.execute('ROLLBACK')


def main():
    import json,sys
    owned=None
    try:
        if sys.argv[1:] not in ([],['--sources']):raise ValueError()
        key=source.legacy.qualification.key_from_stdin(sys.stdin.buffer)
        scope,directory,dll=source.load_config()
        owned=source.OnlineReader(key,scope,directory,dll);key=None
        result=run(owned,source_only=sys.argv[1:]==['--sources'])
        print(json.dumps({'status':'OK','diagnostic':result}))
        return 0
    except Exception:
        print(json.dumps({'status':'FAILED','diagnostic':None}))
        return 1
    finally:
        if owned is not None:owned.close()


if __name__=='__main__':raise SystemExit(main())
