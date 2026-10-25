/* Local engineering extension, never linked into Soul's product libraries.
** Compile against the hosting SQLCipher's sqlite3ext.h, with no SQLite import
** library. All SQLite calls use that host's sqlite3_api_routines. No SQL, key,
** account, message, or filesystem path is logged by this extension.
**
** The original filename and URI survive unchanged, so the system VFS owns
** locking, WAL naming, and shared memory. Only MAIN_DB xRead/xFileSize shift.
** This layout is supported strictly below the QQ 1-GiB layout split; it is
** deliberately not a generic QQ layout decoder. The source must already have
** usable read-only SHM/readmarks, or SQLite may fail READONLY_CANTINIT.
**
** SOULQQ_TEST_OFFSET_ZERO builds a differently named synthetic fixture VFS.
** It changes only the offset; it never enables writes, create, or SHM growth.
** SOULQQ_TEST_WRITER is a separate synthetic-only DLL used to create live
** wrapped-main/WAL fixtures. Production builds never define either macro.
*/
#include "sqlite3ext.h"
#include <limits.h>
#include <stdint.h>
#include <string.h>
SQLITE_EXTENSION_INIT1

#if defined(SOULQQ_TEST_OFFSET_ZERO) && defined(SOULQQ_TEST_WRITER)
# error "Synthetic VFS modes must be compiled into separate DLLs"
#endif
#ifdef SOULQQ_TEST_OFFSET_ZERO
# define QQ_OFFSET ((sqlite3_int64)0)
# define QQ_NAME "soulqq_offset_test_zero"
#elif defined(SOULQQ_TEST_WRITER)
# define QQ_OFFSET ((sqlite3_int64)1024)
# define QQ_NAME "soulqq_offset_test_writer"
#else
# define QQ_OFFSET ((sqlite3_int64)1024)
# define QQ_NAME "soulqq_offset"
#endif
#define QQ_LAYOUT_LIMIT ((sqlite3_int64)0x40000000)

typedef struct QqFile QqFile;
struct QqFile {
  sqlite3_file base;
  sqlite3_file *real;
  sqlite3_int64 offset;
};

static sqlite3_vfs qqVfs;

static sqlite3_vfs *qqParent(sqlite3_vfs *vfs){
  return (sqlite3_vfs *)vfs->pAppData;
}
static QqFile *qqFile(sqlite3_file *file){ return (QqFile *)file; }

static int qqClose(sqlite3_file *file){
  QqFile *p = qqFile(file);
  int rc = p->real->pMethods->xClose(p->real);
  file->pMethods = 0;
  return rc;
}
static int qqRead(sqlite3_file *file, void *buffer, int amount, sqlite3_int64 offset){
  QqFile *p = qqFile(file);
  if( amount<0 || offset<0 || offset>INT64_MAX-p->offset-amount ){
    return SQLITE_IOERR_READ;
  }
  return p->real->pMethods->xRead(p->real, buffer, amount, offset+p->offset);
}
static int qqWrite(sqlite3_file *file, const void *buffer, int amount, sqlite3_int64 offset){
#ifdef SOULQQ_TEST_WRITER
  QqFile *p = qqFile(file);
  if( amount<0 || offset<0 || offset>INT64_MAX-p->offset-amount ) return SQLITE_IOERR_WRITE;
  return p->real->pMethods->xWrite(p->real, buffer, amount, offset+p->offset);
#else
  (void)file; (void)buffer; (void)amount; (void)offset;
  return SQLITE_READONLY;
#endif
}
static int qqTruncate(sqlite3_file *file, sqlite3_int64 size){
#ifdef SOULQQ_TEST_WRITER
  QqFile *p = qqFile(file);
  if( size<0 || size>INT64_MAX-p->offset ) return SQLITE_IOERR_TRUNCATE;
  return p->real->pMethods->xTruncate(p->real, size+p->offset);
#else
  (void)file; (void)size;
  return SQLITE_READONLY;
#endif
}
static int qqSync(sqlite3_file *file, int flags){
#ifdef SOULQQ_TEST_WRITER
  QqFile *p = qqFile(file);
  return p->real->pMethods->xSync(p->real, flags);
#else
  (void)file; (void)flags;
  return SQLITE_READONLY;
#endif
}
static int qqSize(sqlite3_file *file, sqlite3_int64 *size){
  QqFile *p = qqFile(file);
  int rc = p->real->pMethods->xFileSize(p->real, size);
  if( rc!=SQLITE_OK ) return rc;
  if( *size<p->offset || (p->offset && *size>=QQ_LAYOUT_LIMIT) ){
    *size = 0;
    return SQLITE_IOERR_FSTAT;
  }
  *size -= p->offset;
  return SQLITE_OK;
}
static int qqLock(sqlite3_file *file, int lock){
  QqFile *p = qqFile(file);
#ifndef SOULQQ_TEST_WRITER
  if( lock>SQLITE_LOCK_SHARED ) return SQLITE_READONLY;
#endif
  return p->real->pMethods->xLock(p->real, lock);
}
static int qqUnlock(sqlite3_file *file, int lock){
  QqFile *p = qqFile(file);
  return p->real->pMethods->xUnlock(p->real, lock);
}
static int qqReserved(sqlite3_file *file, int *reserved){
  QqFile *p = qqFile(file);
  return p->real->pMethods->xCheckReservedLock(p->real, reserved);
}
static int qqControl(sqlite3_file *file, int op, void *argument){
  QqFile *p = qqFile(file);
#ifdef SOULQQ_TEST_WRITER
  if( op!=SQLITE_FCNTL_MMAP_SIZE ){
    return p->real->pMethods->xFileControl(p->real, op, argument);
  }
#endif
  switch( op ){
    case SQLITE_FCNTL_LOCKSTATE:
    case SQLITE_FCNTL_LAST_ERRNO:
    case SQLITE_FCNTL_HAS_MOVED:
      return p->real->pMethods->xFileControl(p->real, op, argument);
    case SQLITE_FCNTL_FILE_POINTER:
      /* Never hand a caller the unguarded underlying methods/handle. */
      *(sqlite3_file **)argument = file;
      return SQLITE_OK;
    case SQLITE_FCNTL_VFS_POINTER:
      *(sqlite3_vfs **)argument = &qqVfs;
      return SQLITE_OK;
    case SQLITE_FCNTL_VFSNAME:
      *(char **)argument = sqlite3_mprintf("%s", QQ_NAME);
      return *(char **)argument ? SQLITE_OK : SQLITE_NOMEM;
    case SQLITE_FCNTL_MMAP_SIZE:
      /* xFetch is disabled too: an OS mapping uses physical offsets. */
      *(sqlite3_int64 *)argument = 0;
      return SQLITE_OK;
    case SQLITE_FCNTL_SIZE_HINT:
    case SQLITE_FCNTL_CHUNK_SIZE:
    case SQLITE_FCNTL_OVERWRITE:
    case SQLITE_FCNTL_SYNC:
    case SQLITE_FCNTL_COMMIT_PHASETWO:
    case SQLITE_FCNTL_WIN32_SET_HANDLE:
    case SQLITE_FCNTL_BEGIN_ATOMIC_WRITE:
    case SQLITE_FCNTL_COMMIT_ATOMIC_WRITE:
    case SQLITE_FCNTL_ROLLBACK_ATOMIC_WRITE:
    case SQLITE_FCNTL_PERSIST_WAL:
    case SQLITE_FCNTL_POWERSAFE_OVERWRITE:
    case SQLITE_FCNTL_WIN32_AV_RETRY:
    case SQLITE_FCNTL_LOCK_TIMEOUT:
      return SQLITE_READONLY;
    default:
      /* Includes PRAGMA: let SQLite handle it, without forwarding unknown
      ** operations or native handle access to the system VFS. */
      return SQLITE_NOTFOUND;
  }
}
static int qqSector(sqlite3_file *file){
  QqFile *p = qqFile(file);
  return p->real->pMethods->xSectorSize(p->real);
}
static int qqCharacteristics(sqlite3_file *file){
  QqFile *p = qqFile(file);
  return p->real->pMethods->xDeviceCharacteristics(p->real) & ~SQLITE_IOCAP_IMMUTABLE;
}
static int qqShmMap(sqlite3_file *file, int page, int size, int extend, void volatile **out){
  QqFile *p = qqFile(file);
  int rc;
#ifndef SOULQQ_TEST_WRITER
  (void)extend;
#endif
  *out = 0;
  if( p->real->pMethods->iVersion<2 || !p->real->pMethods->xShmMap ){
    return SQLITE_IOERR_SHMMAP;
  }
  /* readonly_shm=1 also prevents writable mapping of an existing SHM file. */
#ifdef SOULQQ_TEST_WRITER
  rc = p->real->pMethods->xShmMap(p->real, page, size, extend, out);
  return rc;
#else
  rc = p->real->pMethods->xShmMap(p->real, page, size, 0, out);
  /* A same-process writer can already own a writable system-VFS shm node.
  ** Still tell the WAL layer this connection cannot update readmarks/index. */
  return rc==SQLITE_OK ? SQLITE_READONLY : rc;
#endif
}
static int qqShmLock(sqlite3_file *file, int offset, int n, int flags){
  QqFile *p = qqFile(file);
  if( p->real->pMethods->iVersion<2 || !p->real->pMethods->xShmLock ){
    return SQLITE_IOERR_SHMLOCK;
  }
  return p->real->pMethods->xShmLock(p->real, offset, n, flags);
}
static void qqShmBarrier(sqlite3_file *file){
  QqFile *p = qqFile(file);
  if( p->real->pMethods->iVersion>=2 && p->real->pMethods->xShmBarrier ){
    p->real->pMethods->xShmBarrier(p->real);
  }
}
static int qqShmUnmap(sqlite3_file *file, int deleteFlag){
  QqFile *p = qqFile(file);
  (void)deleteFlag;
  if( p->real->pMethods->iVersion<2 || !p->real->pMethods->xShmUnmap ) return SQLITE_OK;
  return p->real->pMethods->xShmUnmap(p->real, 0);
}
static int qqFetch(sqlite3_file *file, sqlite3_int64 offset, int amount, void **out){
  (void)file; (void)offset; (void)amount;
  *out = 0;
  return SQLITE_OK;
}
static int qqUnfetch(sqlite3_file *file, sqlite3_int64 offset, void *buffer){
  (void)file; (void)offset; (void)buffer;
  return SQLITE_OK;
}
static const sqlite3_io_methods qqMethods = {
  3, qqClose, qqRead, qqWrite, qqTruncate, qqSync, qqSize, qqLock, qqUnlock,
  qqReserved, qqControl, qqSector, qqCharacteristics, qqShmMap, qqShmLock,
  qqShmBarrier, qqShmUnmap, qqFetch, qqUnfetch
};

static int qqOpen(sqlite3_vfs *vfs, const char *name, sqlite3_file *file, int flags, int *outFlags){
  sqlite3_vfs *parent = qqParent(vfs);
  QqFile *p = qqFile(file);
  int mainDb = (flags & SQLITE_OPEN_MAIN_DB)!=0;
  int actual = 0;
  int rc;
  sqlite3_int64 size;
  memset(p, 0, sizeof(*p));
  p->real = (sqlite3_file *)(p+1);
  memset(p->real, 0, parent->szOsFile);
#ifndef SOULQQ_TEST_WRITER
  if( !name || (!mainDb && !(flags & SQLITE_OPEN_WAL)) ) return SQLITE_READONLY;
  if( mainDb ){
    if( !(flags & SQLITE_OPEN_READONLY)
     || !sqlite3_uri_boolean(name, "readonly_shm", 0)
     || sqlite3_uri_boolean(name, "immutable", 0)
     || sqlite3_uri_boolean(name, "nolock", 0) ) return SQLITE_READONLY;
  }
  /* SQLite's WAL open asks for RW|CREATE even for a read-only database. */
  flags &= ~(SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE | SQLITE_OPEN_DELETEONCLOSE);
  flags |= SQLITE_OPEN_READONLY;
#endif
  rc = parent->xOpen(parent, name, p->real, flags, &actual);
  if( rc!=SQLITE_OK ) return rc;
#ifndef SOULQQ_TEST_WRITER
  if( !(actual & SQLITE_OPEN_READONLY) ){
    p->real->pMethods->xClose(p->real);
    return SQLITE_READONLY;
  }
#endif
  p->offset = mainDb ? QQ_OFFSET : 0;
  if( mainDb ){
    rc = p->real->pMethods->xFileSize(p->real, &size);
#ifdef SOULQQ_TEST_WRITER
    if( rc==SQLITE_OK && size==0 && (actual & SQLITE_OPEN_READWRITE) ){
      const unsigned char prefix[1024] = {0};
      rc = p->real->pMethods->xWrite(p->real, prefix, sizeof(prefix), 0);
      size = sizeof(prefix);
    }
#endif
    if( rc==SQLITE_OK && (size<p->offset || size>=QQ_LAYOUT_LIMIT) ) rc = SQLITE_CANTOPEN;
    if( rc!=SQLITE_OK ){
      p->real->pMethods->xClose(p->real);
      return rc;
    }
  }
  if( outFlags ) *outFlags = actual;
  file->pMethods = &qqMethods;
  return SQLITE_OK;
}
static int qqDelete(sqlite3_vfs *vfs, const char *name, int syncDir){
#ifdef SOULQQ_TEST_WRITER
  return qqParent(vfs)->xDelete(qqParent(vfs), name, syncDir);
#else
  (void)vfs; (void)name; (void)syncDir;
  return SQLITE_READONLY;
#endif
}
static int qqAccess(sqlite3_vfs *vfs, const char *name, int flags, int *out){
  return qqParent(vfs)->xAccess(qqParent(vfs), name, flags, out);
}
static int qqFullPath(sqlite3_vfs *vfs, const char *name, int size, char *out){
  return qqParent(vfs)->xFullPathname(qqParent(vfs), name, size, out);
}
static void *qqDlOpen(sqlite3_vfs *vfs, const char *name){
  return qqParent(vfs)->xDlOpen(qqParent(vfs), name);
}
static void qqDlError(sqlite3_vfs *vfs, int size, char *out){
  qqParent(vfs)->xDlError(qqParent(vfs), size, out);
}
static void (*qqDlSym(sqlite3_vfs *vfs, void *handle, const char *symbol))(void){
  return qqParent(vfs)->xDlSym(qqParent(vfs), handle, symbol);
}
static void qqDlClose(sqlite3_vfs *vfs, void *handle){
  qqParent(vfs)->xDlClose(qqParent(vfs), handle);
}
static int qqRandom(sqlite3_vfs *vfs, int size, char *out){
  return qqParent(vfs)->xRandomness(qqParent(vfs), size, out);
}
static int qqSleep(sqlite3_vfs *vfs, int micros){
  return qqParent(vfs)->xSleep(qqParent(vfs), micros);
}
static int qqTime(sqlite3_vfs *vfs, double *out){
  return qqParent(vfs)->xCurrentTime(qqParent(vfs), out);
}
static int qqError(sqlite3_vfs *vfs, int size, char *out){
  return qqParent(vfs)->xGetLastError(qqParent(vfs), size, out);
}
static int qqTime64(sqlite3_vfs *vfs, sqlite3_int64 *out){
  return qqParent(vfs)->xCurrentTimeInt64(qqParent(vfs), out);
}

#ifdef _WIN32
__declspec(dllexport)
#endif
int sqlite3_extension_init(sqlite3 *db, char **error, const sqlite3_api_routines *api){
  sqlite3_vfs *parent;
  int rc;
  SQLITE_EXTENSION_INIT2(api);
  (void)db; (void)error;
  /* A loaded VFS outlives its bootstrap connection. PERMANENTLY pins the DLL,
  ** so closing that connection cannot leave dangling callback pointers. */
  if( sqlite3_vfs_find(QQ_NAME) ) return SQLITE_OK_LOAD_PERMANENTLY;
  parent = sqlite3_vfs_find(0);
  if( !parent || parent->szOsFile>INT_MAX-(int)sizeof(QqFile) ) return SQLITE_ERROR;
  memset(&qqVfs, 0, sizeof(qqVfs));
  qqVfs.iVersion = parent->iVersion>=2 ? 2 : 1;
  qqVfs.szOsFile = (int)sizeof(QqFile)+parent->szOsFile;
  qqVfs.mxPathname = parent->mxPathname;
  qqVfs.zName = QQ_NAME;
  qqVfs.pAppData = parent;
  qqVfs.xOpen = qqOpen;
  qqVfs.xDelete = qqDelete;
  qqVfs.xAccess = qqAccess;
  qqVfs.xFullPathname = qqFullPath;
  qqVfs.xDlOpen = qqDlOpen;
  qqVfs.xDlError = qqDlError;
  qqVfs.xDlSym = qqDlSym;
  qqVfs.xDlClose = qqDlClose;
  qqVfs.xRandomness = qqRandom;
  qqVfs.xSleep = qqSleep;
  qqVfs.xCurrentTime = qqTime;
  qqVfs.xGetLastError = qqError;
  qqVfs.xCurrentTimeInt64 = parent->iVersion>=2 ? qqTime64 : 0;
  rc = sqlite3_vfs_register(&qqVfs, 0);
  return rc==SQLITE_OK ? SQLITE_OK_LOAD_PERMANENTLY : rc;
}
