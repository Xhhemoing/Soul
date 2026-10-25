"""Equivalent historical NULL query variants; no type/partition pruning."""
import time
import online_source as source


def preferred_strategy(db):
    """Keep useful group/time indexes; otherwise use measured short-circuit scan."""
    try:
        for row in db.execute('PRAGMA index_list("group_msg_table")'):
            if len(row)<5:return 'legacy'
            if row[4]!=0:continue
            name=row[1]
            if type(name) is not str:return 'legacy'
            columns=list(db.execute('PRAGMA index_info("'+name.replace('"','""')+'")'))
            if columns and str(columns[0][2]) in ('40021','40050'):
                return 'legacy'
        return 'time_group_first'
    except Exception:
        return 'legacy'


def query(group,end,strategy):
    projection='SELECT [40001],[40003],CAST([40020] AS BLOB),[40021],[40027],[40030],[40033],[40050] FROM group_msg_table '
    start=end-7*86400
    if strategy=='legacy':
        return projection+'WHERE [40021] IN (?,?) AND [40050]>=? AND [40050]<=? AND [40800] IS NULL LIMIT 100001',(str(group),int(group),start,end)
    if strategy=='null_first':
        return (projection+'NOT INDEXED WHERE CASE WHEN [40800] IS NULL THEN CASE WHEN [40050]>=? AND [40050]<=? THEN [40021] IN (?,?) ELSE 0 END ELSE 0 END LIMIT 100001',
                (start,end,str(group),int(group)))
    if strategy=='time_first':
        return (projection+'NOT INDEXED WHERE CASE WHEN [40050]>=? AND [40050]<=? THEN CASE WHEN [40800] IS NULL THEN [40021] IN (?,?) ELSE 0 END ELSE 0 END LIMIT 100001',
                (start,end,str(group),int(group)))
    if strategy=='time_group_first':
        return (projection+'NOT INDEXED WHERE CASE WHEN [40050]>=? AND [40050]<=? THEN CASE WHEN [40021] IN (?,?) THEN [40800] IS NULL ELSE 0 END ELSE 0 END LIMIT 100001',
                (start,end,str(group),int(group)))
    raise ValueError('UNKNOWN_QUERY_STRATEGY')


def read(db,group,end,strategy):
    sql,parameters=query(group,end,strategy)
    result={}
    for row in db.execute(sql,parameters):
        if len(result)>=100000:source.fail('ROW_LIMIT')
        result[row[0]]=source._identity(row)
    return result


def compare(owned):
    expected=owned.historical_nulls
    if expected is None or owned.approved_group is None:source.fail('SOURCE_MAPPING_UNCONFIRMED')
    work=source.legacy.reader.inside(source.Path(owned.scope['work_dir']),source.ROOT)
    trials=[]
    with source.contextlib.closing(source.legacy.reader.open_readonly(work/'nt_msg.db',owned._key,owned.api)) as db:
        # The legacy pysqlcipher wrapper may auto-COMMIT non-DML statements
        # while retaining an out-of-date in_transaction flag. Explicit mode
        # is required for a multi-query readonly comparison transaction.
        db.isolation_level=None
        db.execute('BEGIN')
        try:
            for strategy in ('null_first','time_first'):
                start=time.perf_counter();deadline=time.monotonic()+55
                db.set_progress_handler(lambda:int(time.monotonic()>=deadline),1000)
                record={'strategy':strategy,'status':'FAILED','ms':None,'rows':None,'missing':None,'extra':None,'conflicts':None}
                try:
                    actual=read(db,owned.approved_group,owned.scope['end_epoch_seconds'],strategy)
                    record.update(status='OK',rows=len(actual),missing=len(expected.keys()-actual.keys()),
                        extra=len(actual.keys()-expected.keys()),conflicts=sum(actual[key]!=expected[key] for key in actual.keys()&expected.keys()))
                    actual.clear()
                except Exception:
                    pass
                finally:
                    record['ms']=round((time.perf_counter()-start)*1000,3)
                    trials.append(record)
                    db.set_progress_handler(None,0)
        finally:
            if db.in_transaction:db.execute('ROLLBACK')
    return trials


def verify_legacy(owned):
    expected=owned.historical_nulls
    if expected is None or owned.approved_group is None:source.fail('SOURCE_MAPPING_UNCONFIRMED')
    work=source.legacy.reader.inside(source.Path(owned.scope['work_dir']),source.ROOT)
    started=time.perf_counter()
    with source.contextlib.closing(source.legacy.reader.open_readonly(work/'nt_msg.db',owned._key,owned.api)) as db:
        db.isolation_level=None
        deadline=time.monotonic()+55
        db.set_progress_handler(lambda:int(time.monotonic()>=deadline),1000)
        actual=read(db,owned.approved_group,owned.scope['end_epoch_seconds'],'legacy')
    result={'ms':round((time.perf_counter()-started)*1000,3),'rows':len(actual),
            'missing':len(expected.keys()-actual.keys()),'extra':len(actual.keys()-expected.keys()),
            'conflicts':sum(actual[key]!=expected[key] for key in actual.keys()&expected.keys())}
    actual.clear()
    return result
