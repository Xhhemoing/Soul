"""Two readonly rowid ranges over a physically frozen archived main database.

The caller explicitly selects the archive strategy; this module never selects
the live database. archive_history chooses covering_rank for eligible archives;
the older rank form remains available for controlled comparisons.
Windows read/shareREAD leases freeze archive main and any zero-length WAL.
Every leased archive file must have exactly one physical hardlink, checked
before restriction, under its lease, and during binding verification.
Nonempty WAL or any rollback journal is unsupported. Only under those leases
may immutable=1 ignore the empty WAL/SHM; no test VFS or permission changes are
used. Returned identities are sensitive local metadata; only stats are safe
to print. No configuration/key/source access happens at module import.
"""
import contextlib
from concurrent.futures import ThreadPoolExecutor
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import re
import threading
import time

import online_source as source


ARCHIVE_ROOT = Path('E:/SoulFeedback')
MAX_ROWS = 100_000
MAX_UID_BYTES = 16 * 1024 * 1024
# Two in-memory rowid sorters, at most two million compact integer entries
# each. This bound covers the measured 1.08M-row archive without unbounded
# temp growth; larger sources keep the serial readonly path.
MAX_SORT_ROWS = 2_000_000
_KERNEL = None


class Unsupported(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


class _Info(ctypes.Structure):
    _fields_ = [('attributes',wintypes.DWORD),('created',wintypes.FILETIME),
                ('accessed',wintypes.FILETIME),('written',wintypes.FILETIME),
                ('volume',wintypes.DWORD),('size_high',wintypes.DWORD),
                ('size_low',wintypes.DWORD),('links',wintypes.DWORD),
                ('index_high',wintypes.DWORD),('index_low',wintypes.DWORD)]


def _kernel():
    global _KERNEL
    if os.name != 'nt':
        raise Unsupported('PLATFORM_UNSUPPORTED')
    if _KERNEL is None:
        api=ctypes.WinDLL('kernel32',use_last_error=True)
        api.CreateFileW.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,
            ctypes.c_void_p,wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
        api.CreateFileW.restype=wintypes.HANDLE
        api.CloseHandle.argtypes=[wintypes.HANDLE];api.CloseHandle.restype=wintypes.BOOL
        api.GetFileInformationByHandle.argtypes=[wintypes.HANDLE,ctypes.POINTER(_Info)]
        api.GetFileInformationByHandle.restype=wintypes.BOOL
        api.GetFinalPathNameByHandleW.argtypes=[wintypes.HANDLE,wintypes.LPWSTR,wintypes.DWORD,wintypes.DWORD]
        api.GetFinalPathNameByHandleW.restype=wintypes.DWORD
        api.GetCurrentThread.argtypes=[];api.GetCurrentThread.restype=wintypes.HANDLE
        api.GetThreadPriority.argtypes=[wintypes.HANDLE];api.GetThreadPriority.restype=ctypes.c_int
        api.SetThreadPriority.argtypes=[wintypes.HANDLE,ctypes.c_int];api.SetThreadPriority.restype=wintypes.BOOL
        _KERNEL=api
    return _KERNEL


def _normal(path):
    return os.path.normcase(str(path))


def _guard(path, root):
    try:
        path=Path(path)
        resolved=path.resolve(strict=True)
        if not path.is_absolute() or not resolved.is_relative_to(Path(root).resolve(strict=True)) or not resolved.is_file():
            raise ValueError()
        if any(node.is_symlink() or node.is_junction() for node in (path,*path.parents)):
            raise ValueError()
        return resolved
    except Exception:
        raise Unsupported('PATH_UNSUPPORTED') from None


class _File:
    def __init__(self, handle):
        self.handle=handle

    def _information(self):
        info=_Info()
        if not _kernel().GetFileInformationByHandle(self.handle,ctypes.byref(info)):
            raise Unsupported('LEASE_UNAVAILABLE')
        if info.attributes & (0x10 | 0x400):
            raise Unsupported('PATH_UNSUPPORTED')
        return info

    def information(self):
        info=self._information()
        return (info.volume,info.index_high,info.index_low),(info.size_high<<32)|info.size_low

    def require_single_link(self):
        if self._information().links!=1:
            raise Unsupported('PATH_UNSUPPORTED')

    def final_path(self):
        buffer=ctypes.create_unicode_buffer(32768)
        size=_kernel().GetFinalPathNameByHandleW(self.handle,buffer,len(buffer),0)
        if not size or size>=len(buffer):
            raise Unsupported('PATH_UNSUPPORTED')
        value=buffer.value
        if value.startswith('\\\\?\\UNC\\'):
            value='\\\\'+value[8:]
        elif value.startswith('\\\\?\\'):
            value=value[4:]
        return Path(value)


@contextlib.contextmanager
def _file(path, *, access=0x80000000, share=1):
    # OPEN_REPARSE_POINT rejects a raced final symlink via information().
    handle=_kernel().CreateFileW(str(path),access,share,None,3,0x80|0x00200000,None)
    if handle in (None,ctypes.c_void_p(-1).value):
        raise Unsupported('LEASE_UNAVAILABLE')
    try:
        yield _File(handle)
    finally:
        _kernel().CloseHandle(handle)


class _Lease:
    def __init__(self,path,root,main,wal):
        self.path,self.root,self.main,self.wal=path,root,main,wal
        self.identity=main.information()[0]

    def verify(self):
        path=_guard(self.path,self.root)
        self.main.require_single_link()
        if _normal(self.main.final_path())!=_normal(path):
            raise Unsupported('PATH_UNSUPPORTED')
        with _file(path,access=0x80,share=7) as current:
            current.require_single_link()
            if current.information()[0]!=self.identity:
                raise Unsupported('PATH_UNSUPPORTED')
        if Path(str(path)+'-journal').exists():
            raise Unsupported('SIDECAR_UNSUPPORTED')
        wal_path=Path(str(path)+'-wal')
        if self.wal is None:
            if wal_path.exists():
                raise Unsupported('SIDECAR_UNSUPPORTED')
        else:
            _guard(wal_path,self.root)
            self.wal.require_single_link()
            with _file(wal_path,access=0x80,share=7) as current:
                current.require_single_link()
                if current.information()!=self.wal.information() or current.information()[1]!=0:
                    raise Unsupported('SIDECAR_UNSUPPORTED')


@contextlib.contextmanager
def _archive_lease(path, live, root=ARCHIVE_ROOT):
    path=_guard(path,root)
    try:
        live=Path(live).resolve(strict=True)
        if _normal(path)==_normal(live):
            raise Unsupported('LIVE_SOURCE')
        # Reject hardlink aliases before acquiring any restrictive lease.
        # These attribute-only handles allow all sharing and cannot stall QQ.
        # The authoritative identity check is repeated under the main lease.
        with _file(path,access=0x80,share=7) as candidate:
            initial_id=candidate.information()[0]
            with _file(live,access=0x80,share=7) as current:
                if initial_id==current.information()[0]:
                    raise Unsupported('LIVE_SOURCE')
            candidate.require_single_link()
        with contextlib.ExitStack() as stack:
            main=stack.enter_context(_file(path))
            main_id,_=main.information()
            if main_id!=initial_id:
                raise Unsupported('PATH_UNSUPPORTED')
            main.require_single_link()
            if _normal(main.final_path())!=_normal(path):
                raise Unsupported('PATH_UNSUPPORTED')
            # Attribute-only, maximally shared live handle never blocks QQ.
            with _file(live,access=0x80,share=7) as live_file:
                if live_file.information()[0]==main_id:
                    raise Unsupported('LIVE_SOURCE')
            if Path(str(path)+'-journal').exists():
                raise Unsupported('SIDECAR_UNSUPPORTED')
            wal_path=Path(str(path)+'-wal');wal=None
            if wal_path.exists():
                wal_path=_guard(wal_path,root)
                # A WAL alias can target a live WAL rather than the live main.
                # Reject all aliases with a share-all metadata handle first.
                with _file(wal_path,access=0x80,share=7) as candidate:
                    candidate.require_single_link()
                    wal_identity,wal_size=candidate.information()
                    if wal_size!=0:
                        raise Unsupported('SIDECAR_UNSUPPORTED')
                wal=stack.enter_context(_file(wal_path))
                wal.require_single_link()
                if wal.information()!=(wal_identity,0) or _normal(wal.final_path())!=_normal(wal_path.resolve()):
                    raise Unsupported('SIDECAR_UNSUPPORTED')
            lease=_Lease(path,root,main,wal)
            lease.verify()
            yield lease
            lease.verify()
    except Unsupported:
        raise
    except Exception:
        raise Unsupported('PATH_UNSUPPORTED') from None


@contextlib.contextmanager
def _below_normal():
    api=_kernel();handle=api.GetCurrentThread();previous=api.GetThreadPriority(handle)
    if previous==0x7fffffff or not api.SetThreadPriority(handle,-1):
        raise Unsupported('PRIORITY_UNSUPPORTED')
    try:
        yield
    finally:
        if not api.SetThreadPriority(handle,previous):
            raise Unsupported('PRIORITY_UNSUPPORTED')


def _schema_rows(db,sql):
    try:
        return list(db.execute(sql))
    except Exception:
        raise Unsupported('READ_FAILED') from None


def _check_schema(db):
    try:
        table=_schema_rows(db,"SELECT type,sql FROM sqlite_master WHERE name='group_msg_table'")
        if len(table)!=1 or table[0][0]!='table' or re.search(r'WITHOUT\s+ROWID',table[0][1],re.I):
            raise ValueError()
        columns=_schema_rows(db,'PRAGMA table_info(group_msg_table)')
        required={'40001','40003','40020','40021','40027','40030','40033','40050','40800'}
        if not required.issubset({row[1] for row in columns}) or any(row[1].lower() in ('rowid','_rowid_','oid') for row in columns):
            raise ValueError()
        primary=[row for row in columns if row[5]]
        if len(primary)!=1 or primary[0][1]!='40001' or primary[0][2].upper()!='INTEGER':
            raise ValueError()
        # INTEGER PRIMARY KEY DESC gets a separate PK index and is not alias.
        if any(row[3]=='pk' for row in _schema_rows(db,'PRAGMA index_list(group_msg_table)')):
            raise ValueError()
    except Unsupported:
        raise
    except Exception:
        raise Unsupported('SCHEMA_UNSUPPORTED') from None


def _quoted_index(name):
    if type(name) is not str or not name or len(name)>1024 or '\x00' in name:
        raise Unsupported('SCHEMA_UNSUPPORTED')
    return '"'+name.replace('"','""')+'"'


def _covering_index(db):
    """Accept only the observed narrow, complete ordinary index layout.

    Names remain local schema metadata. No global message rowids are returned
    to Python: the median remains an uncorrelated SQL scalar expression.
    """
    indexes=list(db.execute('PRAGMA index_list(group_msg_table)'))
    if len(indexes)>64:raise Unsupported('SCHEMA_UNSUPPORTED')
    for index in indexes:
        if len(index)<5 or index[2]!=0 or index[3]!='c' or index[4]!=0:continue
        quoted=_quoted_index(index[1])
        columns=list(db.execute('PRAGMA index_xinfo('+quoted+')'))
        if len(columns)!=3:continue
        if any(len(row)!=6 for row in columns):continue
        if [(row[2],row[3],row[4],row[5]) for row in columns[:2]] != [
                ('40027',0,'BINARY',1),('40003',0,'BINARY',1)]:continue
        if any(type(row[1]) is not int or row[1]<0 for row in columns[:2]):continue
        if columns[2][1:] != (-1,None,0,'BINARY',0):continue
        # Force both passes over a covering index. Reject planner changes
        # rather than silently returning to the expensive payload scan.
        median=_midpoint(index[1])
        details=[row[3] for row in db.execute('EXPLAIN QUERY PLAN SELECT '+median)]
        expected='SCAN group_msg_table USING COVERING INDEX '+index[1]
        scans=[detail for detail in details if detail.upper().startswith(('SCAN ','SEARCH '))
               and detail.upper()!='SCAN CONSTANT ROW']
        if scans==[expected,expected]:return index[1]
    raise Unsupported('COVERING_INDEX_UNSUPPORTED')


def _midpoint(covering_index=None):
    hint='NOT INDEXED' if covering_index is None else 'INDEXED BY '+_quoted_index(covering_index)
    count_hint='' if covering_index is None else ' '+hint
    return ('(SELECT _rowid_ FROM group_msg_table '+hint+' ORDER BY _rowid_ '
            'LIMIT 1 OFFSET (SELECT (COUNT(*)-1)/2 FROM group_msg_table'+count_hint+'))')


def _query(group,end,side,*,covering_index=None):
    if side not in (0,1) or type(end) is not int or end<7*86400:
        raise Unsupported('PATH_UNSUPPORTED')
    try:
        number=int(group)
        if not str(group).isascii() or not str(group).isdecimal() or not 0<number<2**63:
            raise ValueError()
    except Exception:
        raise Unsupported('PATH_UNSUPPORTED') from None
    op='<=' if side==0 else '>'
    # Lower median by rank, not numeric distance: sparse/extreme rowids do not
    # skew the split. Empty tables yield NULL, so both complementary sides are
    # empty. ORDER BY walks the verified rowid alias, without sorting payloads.
    # The opt-in covering form sorts only rowids from a validated narrow index
    # in connection-local memory; the default retains the original query.
    midpoint=_midpoint(covering_index)
    sql=('SELECT [40001],[40003],CASE WHEN length(CAST([40020] AS BLOB))<=65536 '
         'THEN CAST([40020] AS BLOB) ELSE NULL END,[40021],[40027],[40030],[40033],[40050],'
         'length(CAST([40020] AS BLOB)) '
         'FROM group_msg_table WHERE _rowid_ '+op+' '+midpoint+
         ' AND [40021] IN (?,?) AND [40050]>=? AND [40050]<=? AND [40800] IS NULL LIMIT 100001')
    return sql,(str(group),number,end-7*86400,end)


@contextlib.contextmanager
def _open_connection(owned,path):
    connection=None
    try:
        connection=owned.api.connect(path.as_uri()+'?mode=ro&immutable=1&readonly_shm=1',
                                     uri=True,isolation_level=None,timeout=0.1)
        source.legacy.reader.apply_key(connection,owned._key)
        connection.execute('PRAGMA query_only=ON')
        connection.execute('PRAGMA temp_store=MEMORY')
        connection.execute('PRAGMA mmap_size=0')
        deadline=time.monotonic()+45
        connection.set_progress_handler(lambda:int(time.monotonic()>=deadline),1000)
        yield connection
    finally:
        if connection is not None:
            connection.close()


class _Budget:
    def __init__(self):
        self.rows=self.size=0
        self.lock=threading.Lock();self.stop=threading.Event()

    def observe(self,uid):
        with self.lock:
            self.rows+=1;self.size+=len(uid or b'')
            if self.rows>MAX_ROWS or self.size>MAX_UID_BYTES:
                self.stop.set()
                raise Unsupported('LIMIT_EXCEEDED')


def _merge(parts):
    result={}
    for part in parts:
        if result.keys() & part.keys():
            result.clear()
            raise Unsupported('IDENTITY_CONFLICT')
        result.update(part)
    return result


def _collect(open_connection,group,end,*,priority=_below_normal,strategy='rank'):
    if strategy not in ('rank','covering_rank'):raise Unsupported('STRATEGY_UNSUPPORTED')
    started=time.perf_counter();budget=_Budget();barrier=threading.Barrier(2)
    with open_connection() as master:
        _check_schema(master)
        covering_index=_covering_index(master) if strategy=='covering_rank' else None
        if covering_index is not None:
            # ORDER BY retains global rowids only inside SQLite. Bound that
            # temporary memory using a covering aggregate, never payloads.
            count=master.execute('SELECT COUNT(*) FROM group_msg_table INDEXED BY '+
                                 _quoted_index(covering_index)).fetchone()
            if count is None or len(count)!=1 or type(count[0]) is not int or count[0]<0:
                raise Unsupported('SCHEMA_UNSUPPORTED')
            if count[0]>MAX_SORT_ROWS:raise Unsupported('SORT_LIMIT_EXCEEDED')

    def worker(side):
        result={};start=time.perf_counter()
        try:
            with priority():
                barrier.wait(timeout=5)
                with open_connection() as db:
                    if covering_index is not None:
                        db.execute('PRAGMA temp_store=MEMORY')
                        if db.execute('PRAGMA temp_store').fetchone()!=(2,):
                            raise Unsupported('SCHEMA_UNSUPPORTED')
                        if _covering_index(db)!=covering_index:raise Unsupported('SCHEMA_UNSUPPORTED')
                    deadline=time.monotonic()+45
                    db.set_progress_handler(lambda:int(budget.stop.is_set() or time.monotonic()>=deadline),1000)
                    sql,params=_query(group,end,side,covering_index=covering_index)
                    for row in db.execute(sql,params):
                        if len(row)!=9 or type(row[0]) is not int or row[0] in result or (row[2] is not None and type(row[2]) is not bytes):
                            raise Unsupported('IDENTITY_CONFLICT')
                        if type(row[8]) is int and row[8]>65536:
                            raise Unsupported('LIMIT_EXCEEDED')
                        if row[8] is not None and (type(row[8]) is not int or row[8]<0 or row[2] is None or len(row[2])!=row[8]):
                            raise Unsupported('IDENTITY_CONFLICT')
                        budget.observe(row[2])
                        result[row[0]]=source._identity(row[:8])
            return result,round((time.perf_counter()-start)*1000,3)
        except Exception as error:
            budget.stop.set();barrier.abort();result.clear()
            if isinstance(error,Unsupported):
                raise
            raise Unsupported('READ_FAILED') from None

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(worker,side) for side in (0,1)]
        try:
            finished=[future.result() for future in futures]
        except Exception:
            budget.stop.set();barrier.abort()
            for future in futures:future.cancel()
            # Executor waits for running workers before any file lease exits.
            raise
    result=_merge([part for part,_ in finished])
    return result,{'workers':2,'elapsed_ms':round((time.perf_counter()-started)*1000,3),
                   'rows':len(result),'worker_rows':[len(part) for part,_ in finished],
                   'worker_ms':[elapsed for _,elapsed in finished]}


def read(owned,group,*,strategy='rank'):
    """Bounded archive read. Unsupported/failure never returns partial results."""
    try:
        path=_guard(Path(owned.scope['work_dir'])/'nt_msg.db',ARCHIVE_ROOT)
        live=Path(owned.source_dir)/'nt_msg.db'
        end=owned.scope['end_epoch_seconds']
        with source.legacy.reader.native_stderr_suppressed(),_archive_lease(path,live,ARCHIVE_ROOT) as lease:
            @contextlib.contextmanager
            def open_bound():
                lease.verify()
                with _open_connection(owned,path) as db:
                    lease.verify()
                    yield db
                    lease.verify()
            return _collect(open_bound,group,end,strategy=strategy)
    except Unsupported:
        raise
    except Exception:
        raise Unsupported('READ_FAILED') from None
