"""Dedicated owned comparison: safe counts only, no key/body/ID persistence."""
import contextlib
import json
import sys
import time

import cold_profile
import historical_query
import online_source as source
import profile_online


def _peak_working_set_mib():
    try:
        import ctypes
        from ctypes import wintypes
        class Counters(ctypes.Structure):
            _fields_=[('cb',wintypes.DWORD),('faults',wintypes.DWORD),
                *[(name,ctypes.c_size_t) for name in ('peak','current','paged_peak','paged',
                'nonpaged_peak','nonpaged','pagefile','pagefile_peak')]]
        api=ctypes.WinDLL('psapi',use_last_error=True)
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.GetCurrentProcess.restype=wintypes.HANDLE
        api.GetProcessMemoryInfo.argtypes=[wintypes.HANDLE,ctypes.POINTER(Counters),wintypes.DWORD]
        counters=Counters();counters.cb=ctypes.sizeof(counters)
        if not api.GetProcessMemoryInfo(kernel.GetCurrentProcess(),ctypes.byref(counters),counters.cb):return None
        return round(counters.peak/(1024*1024),3)
    except Exception:return None


def main():
    record={'status':'FAILED','cold':None,'archive_read':None,'archive_error':None,'verification':None,'expanded':None,
        'process_peak_working_set_mib':None,'process_cpu_ms':None}
    if sys.argv[1:]==['--candidate-sources']:record['expanded_ms']=None
    if sys.argv[1:]==['--sources']:record['expanded_ms']=None
    if sys.argv[1:]==['--default']:record['preview_check']=None
    owned=key=None
    try:
        with contextlib.redirect_stdout(profile_online._Sink()),contextlib.redirect_stderr(profile_online._Sink()),source.legacy.reader.native_stderr_suppressed():
            try:
                if sys.argv[1:] not in (['--candidate'],['--candidate-sources'],['--default'],['--layout'],['--sources']):raise ValueError()
                key=source.legacy.qualification.key_from_stdin(sys.stdin.buffer)
                scope,directory,dll=source.load_config()
                owned=source.OnlineReader(key,scope,directory,dll);key=None
                if sys.argv[1:]==['--layout']:
                    import parallel_history as history
                    path=history._guard(source.Path(scope['work_dir'])/'nt_msg.db',history.ARCHIVE_ROOT)
                    with history._archive_lease(path,directory/'nt_msg.db',history.ARCHIVE_ROOT):
                        with history._open_connection(owned,path) as db:
                            history._check_schema(db)
                            index=history._covering_index(db)
                            record['archive_read']={'sort_row_count':db.execute('SELECT COUNT(*) FROM group_msg_table INDEXED BY '+history._quoted_index(index)).fetchone()[0]}
                    record['status']='OK'
                elif sys.argv[1:]==['--sources']:
                    work=source.legacy.reader.inside(source.Path(scope['work_dir']),source.ROOT)
                    with contextlib.closing(source.legacy.reader.open_readonly(work/'group_info.db',owned._key,owned.api)) as groups:
                        owned.approved_group=source.legacy.qualification.metadata.resolve_group(groups,scope)
                    with owned.connect('group_info.db') as groups:
                        current_group=source.legacy.qualification.metadata.resolve_group(groups,scope)
                        if str(current_group)!=str(owned.approved_group):source.fail('GROUP_MAPPING_CONFLICT')
                    owned.historical_nulls=owned.read_historical_nulls(owned.approved_group)
                    record['archive_read']=getattr(owned,'history_read_stats',None)
                    import expanded_sources
                    start=time.perf_counter()
                    record['expanded']=expanded_sources.run(owned)
                    record['expanded_ms']=round((time.perf_counter()-start)*1000,3)
                    record['status']='OK'
                else:
                    if sys.argv[1:]!=['--default']:
                        import parallel_history
                        def read(group):
                            try:
                                mapping,stats=parallel_history.read(owned,group,strategy='covering_rank')
                            except parallel_history.Unsupported as error:
                                record['archive_error']=error.code
                                raise
                            record['archive_read']=stats
                            return mapping
                        owned.read_historical_nulls=read
                    record['cold']=cold_profile.run(owned)
                    if sys.argv[1:]==['--default']:
                        record['archive_read']=getattr(owned,'history_read_stats',None)
                    if record['cold']['status']!='OK':raise ValueError()
                    record['verification']=historical_query.verify_legacy(owned)
                    if any(record['verification'][key] for key in ('missing','extra','conflicts')):raise ValueError()
                    if sys.argv[1:]==['--candidate-sources']:
                        import expanded_sources
                        start=time.perf_counter()
                        record['expanded']=expanded_sources.run(owned)
                        record['expanded_ms']=round((time.perf_counter()-start)*1000,3)
                    if sys.argv[1:]==['--default']:
                        import preview_check
                        record['preview_check']=preview_check.run(owned)
                    record['status']='OK'
            finally:
                key=None
                if owned is not None:owned.close()
                record['process_peak_working_set_mib']=_peak_working_set_mib()
                record['process_cpu_ms']=round(time.process_time()*1000,3)
    except Exception:
        record['status']='FAILED'
    print(json.dumps(record,allow_nan=False))
    return 0 if record['status']=='OK' else 1


if __name__=='__main__':raise SystemExit(main())
