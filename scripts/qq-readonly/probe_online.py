"""One scoped online diagnostic; fixed stage/error and counts only."""
import json
import sys
import online_source as source


def safe_record(bundle):
    return {'status':'OK','stage':'ready','error':'none','error_kind':'none',
            'summary':source.safe_summary(bundle),'storage':dict(bundle['storage_diagnostics']),
            'comparison':dict(bundle['historical_null_comparison']) if bundle['historical_null_comparison'] is not None else None}


def fts_presence(owned):
    """Exact old IDs plus same-group positive controls; retain only counters."""
    import fts_diagnostics
    import fts_projection
    with source.legacy.reader.native_stderr_suppressed():
        owned.stage = 'bind_original_group'
        work = source.legacy.reader.inside(source.Path(owned.scope['work_dir']), source.ROOT)
        with source.contextlib.closing(source.legacy.reader.open_readonly(work/'group_info.db', owned._key, owned.api)) as db:
            original_group = source.legacy.qualification.metadata.resolve_group(db, owned.scope)
        owned.stage = 'verify_current_group'
        with owned.connect('group_info.db') as db:
            group = source.legacy.qualification.metadata.resolve_group(db, owned.scope)
            if str(group) != str(original_group):
                source.fail('GROUP_MAPPING_CONFLICT')
        owned.stage = 'read_original_nulls'
        historical = owned.read_historical_nulls(group)
        owned.stage = 'read_current_window'
        targets, controls, partitions = {}, {}, set()

        def expected(row):
            identity = source._identity(row)
            if identity is None:
                return None
            return {'id':row[0], 'seq':identity['seq'], 'peer':identity['peer'],
                    'sender_uid':identity['sender_uid'], 'time':identity['time'], 'partition':row[4]}

        with owned.connect('nt_msg.db') as db:
            db.execute('BEGIN')
            try:
                ids = list(historical)
                for start in range(0, len(ids), 400):
                    for row in source._select_rows(db, group, 0, 0, identities=ids[start:start+400]):
                        if source._identity(row) != historical[row[0]] or historical[row[0]] is None:
                            continue
                        partitions.add(row[4])
                        if row[9] == 'null':
                            targets[row[0]] = expected(row)
                now = int(source.time.time())
                for row in source._select_rows(db, group, now-7*86400, now, partitions=tuple(partitions)):
                    result = source._storage(row).projected_result
                    target = expected(row)
                    if result and result.direct_text and target is not None:
                        controls[row[0]] = target
                        if len(controls) == 16:
                            break
            finally:
                db.execute('ROLLBACK')
        with owned.connect('group_msg_fts.db') as db:
            db.execute('BEGIN')
            try:
                missing = fts_diagnostics.metadata_presence(db, targets)
                positive = fts_diagnostics.metadata_presence(db, controls)
                projections, projection_counts = fts_projection.read_fts_projections(db, controls)
                # Text from positive controls is never emitted or saved.
                projections.clear()
            finally:
                db.execute('ROLLBACK')
        counts = {'original_null_rows':len(historical),
                  **{'missing_'+key:value for key,value in missing.items()},
                  **{'control_metadata_'+key:value for key,value in positive.items()},
                  **{'control_projection_'+key:value for key,value in projection_counts.items()}}
        return {'status':'OK','stage':'ready','error':'none','error_kind':'none',
                'summary':None,'storage':counts,'comparison':None}


def main():
    owned = None
    stage = 'load_config'
    try:
        key = source.legacy.qualification.key_from_stdin(sys.stdin.buffer)
        scope, directory, dll = source.load_config()
        stage = 'load_extension'
        owned = source.OnlineReader(key, scope, directory, dll)
        key = None
        if sys.argv[1:] == ['--fts-presence']:
            record = fts_presence(owned)
        elif sys.argv[1:] == ['--plan']:
            with source.legacy.reader.native_stderr_suppressed():
                work = source.legacy.reader.inside(source.Path(scope['work_dir']),source.ROOT)
                with source.contextlib.closing(source.legacy.reader.open_readonly(work/'group_info.db',owned._key,owned.api)) as original:
                    group = source.legacy.qualification.metadata.resolve_group(original,scope)
                with owned.connect('nt_msg.db') as db:
                    plan = {'indexes':0,**{'index_has_'+str(number):0 for number in (40001,40003,40021,40027,40030,40050)},
                            'in_uses_index':0,'in_temp_sort':0,'cast_uses_index':0,'cast_temp_sort':0}
                    for index in db.execute('PRAGMA index_list(group_msg_table)'):
                        plan['indexes']+=1
                        name=index[1].replace("'","''")
                        columns={str(row[2]) for row in db.execute("PRAGMA index_info('"+name+"')")}
                        for number in (40001,40003,40021,40027,40030,40050):
                            plan['index_has_'+str(number)]+=int(str(number) in columns)
                    for label,where,params in (('in','[40021] IN (?,?)',(str(group),int(group))),('cast','CAST([40021] AS TEXT)=?',(str(group),))):
                        details=' '.join(row[3] for row in db.execute('EXPLAIN QUERY PLAN SELECT [40001] FROM group_msg_table WHERE '+where+' AND [40050]>=? AND [40050]<=? ORDER BY [40050],[40001] LIMIT 100001',(*params,scope['end_epoch_seconds']-7*86400,int(source.time.time()))))
                        plan[label+'_uses_index']=int('USING INDEX' in details or 'USING COVERING INDEX' in details)
                        plan[label+'_temp_sort']=int('TEMP B-TREE' in details)
            record={'status':'OK','stage':'ready','error':'none','error_kind':'none','summary':None,'storage':plan,'comparison':None}
        else:
            bundle = owned.refresh()
            record = safe_record(bundle)
            source.legacy.preview._clear(bundle)
    except Exception as error:
        stage = owned.stage if owned is not None else stage
        allowed = {'load_config','load_extension','bind_original_group','verify_current_group','read_original_nulls','read_current_window','ready'}
        stage = stage if stage in allowed else 'unknown'
        code = str(error) if isinstance(error,source.OnlineError) else 'ONLINE_READ_FAILED'
        if code not in {'ONLINE_READ_FAILED','GROUP_MAPPING_CONFLICT','GROUP_NOT_UNIQUE','SOURCE_MAPPING_UNCONFIRMED','ROW_LIMIT','TEXT_LIMIT','UNSUPPORTED_LAYOUT','SCHEMA_UNCONFIRMED','TIME_SCHEMA_UNCONFIRMED','INVALID_CONFIG','INVALID_PATH','SELF_UNCONFIRMED'}:
            code = 'ONLINE_READ_FAILED'
        record = {'status':'FAILED','stage':stage,'error':code,'error_kind':owned.last_error_kind if owned else 'other','summary':None,'storage':None,'comparison':None}
    finally:
        if owned is not None:
            owned.close()
    print(json.dumps(record))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
