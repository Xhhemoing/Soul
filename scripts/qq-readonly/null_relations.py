"""Test narrowly specified metadata relations; never infer a cause or body.

40002 is only an auxiliary random value with possible collisions. Sequence
modulo is a diagnostic hypothesis, not a normalization rule for acquisition.
"""
from collections import defaultdict
import missing_metadata as metadata
import online_source as source
from status_envelope import classify,shape


def compare(missing,controls,randoms):
    names=('target_rows','control_rows','seq_over_u32_rows','seq_negative_rows',
        'exact_sequence_rows','unique_mod32_identity_rows','ambiguous_mod32_identity_rows',
        'unique_author_time_rows','ambiguous_author_time_rows','same_second_any_author_rows',
        'unique_random_author_time_rows','ambiguous_random_author_time_rows','random_missing_rows')
    result=dict.fromkeys(names,0);result.update(target_rows=len(missing),control_rows=len(controls))
    indexes={key:defaultdict(list) for key in ('seq','mod','author_time','second','random')}
    def identity(row):
        value=source._identity(row)
        if value is None:return None
        return (value['peer'],value['group'],value['author'],value['sender_uid'],value['time'],type(row[4]).__name__,row[4])
    for row in controls:
        key=identity(row)
        if key is None or type(row[1]) is not int:continue
        indexes['seq'][(key[0],key[5],key[6],row[1])].append(row[0])
        indexes['mod'][(key,row[1]%(2**32))].append(row[0])
        indexes['author_time'][key].append(row[0])
        indexes['second'][key[4]].append(row[0])
        if type(randoms.get(row[0])) is int and randoms[row[0]]!=0:
            indexes['random'][(key,randoms[row[0]])].append(row[0])
    for row in missing:
        key=identity(row)
        if key is None or type(row[1]) is not int:continue
        result['seq_over_u32_rows']+=int(row[1]>=2**32)
        result['seq_negative_rows']+=int(row[1]<0)
        result['exact_sequence_rows']+=int(bool(indexes['seq'].get((key[0],key[5],key[6],row[1]))))
        result['same_second_any_author_rows']+=int(bool(indexes['second'].get(key[4])))
        for bucket,label,value in (('mod','mod32_identity',(key,row[1]%(2**32))),('author_time','author_time',key),
                                   ('random','random_author_time',(key,randoms.get(row[0])))):
            if bucket=='random' and (type(randoms.get(row[0])) is not int or randoms[row[0]]==0):
                result['random_missing_rows']+=1;continue
            size=len(indexes[bucket].get(value,()))
            result['unique_'+label+'_rows']+=int(size==1)
            result['ambiguous_'+label+'_rows']+=int(size>1)
    return result


def run(owned):
    """Reuse the already loaded authorization and original identity anchors."""
    if owned.approved_group is None or owned.historical_nulls is None:
        source.fail('SOURCE_MAPPING_UNCONFIRMED')
    group=owned.approved_group
    with owned.connect('group_info.db') as groups:
        if str(source.legacy.qualification.metadata.resolve_group(groups,owned.scope))!=str(group):
            source.fail('GROUP_MAPPING_CONFLICT')
    with owned.connect('nt_msg.db') as db:
        db.execute('BEGIN')
        try:
            columns=metadata._columns(db);current={};ids=list(owned.historical_nulls)
            for offset in range(0,len(ids),400):
                current.update((row[0],row) for row in metadata._select(db,columns,group,ids=ids[offset:offset+400]))
            missing=[row for key,row in current.items() if row[12]=='null' and
                     owned.historical_nulls[key] is not None and source._identity(row)==owned.historical_nulls[key]]
            partitions=tuple({row[4] for row in current.values()})
            controls=[row for row in metadata._select(db,columns,group,partitions=partitions,
                start=owned.scope['end_epoch_seconds']-7*86400,end=owned.scope['end_epoch_seconds']) if row[12]=='blob']
            randoms={};selected=list({row[0] for row in (*missing,*controls)})
            if '40002' in columns:
                for offset in range(0,len(selected),400):
                    batch=selected[offset:offset+400]
                    sql='SELECT [40001],CASE WHEN typeof([40002])=\'integer\' THEN [40002] ELSE NULL END FROM group_msg_table WHERE [40021] IN (?,?) AND [40001] IN ('+','.join('?' for _ in batch)+')'
                    randoms.update(db.execute(sql,(str(group),int(group),*batch)))
            result=compare(missing,controls,randoms)
            result['random_column_present']=int('40002' in columns)
            result['original_rows']=len(owned.historical_nulls)
            if '40850' in columns:
                import quote_candidates
                result['quote_candidates']=quote_candidates.count(db,group,partitions,
                    owned.scope['end_epoch_seconds']-7*86400,int(source.time.time()),missing)
            else:result['quote_candidates']=None
            names=('known_status_only','unrecognized','malformed','over_limit','unavailable',
                   'missing_time','zero_time','same_time','other_time','unknown_time',
                   'missing_marker','zero_marker','nonzero_marker','unknown_marker','unread')
            result['status40600']={key+'_rows':0 for key in names}
            result['unrecognized_status_shapes']=[]
            if '40600' in columns:
                target_ids=[row[0] for row in missing];processed=0;total_bytes=0
                for offset in range(0,len(target_ids),400):
                    batch=target_ids[offset:offset+400]
                    sql='SELECT typeof([40600]),length(CAST([40600] AS BLOB)),CASE WHEN typeof([40600])=\'blob\' AND length([40600])<=65536 THEN [40600] ELSE NULL END,[40050] FROM group_msg_table WHERE [40021] IN (?,?) AND [40001] IN ('+','.join('?' for _ in batch)+')'
                    for kind,size,raw,stamp in db.execute(sql,(str(group),int(group),*batch)):
                        total_bytes+=len(raw or b'')
                        if total_bytes>16*1024*1024:break
                        labels=('over_limit','unknown_time','unknown_marker') if kind=='blob' and type(size) is int and size>65536 else classify(raw,stamp)
                        for label in labels:result['status40600'][label+'_rows']+=1
                        if labels[0]=='unrecognized' and len(result['unrecognized_status_shapes'])<16:
                            result['unrecognized_status_shapes'].append(shape(raw))
                        processed+=1
                    if total_bytes>16*1024*1024:break
                result['status40600']['unread_rows']=len(missing)-processed
            else:result['status40600']['unavailable_rows']=len(missing)
            return result
        finally:db.execute('ROLLBACK')
