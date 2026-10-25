"""Readonly archive strategy dispatch; no partial results or live fallback."""
import contextlib
from pathlib import Path
import time

import historical_query
import online_source as source
import parallel_history as parallel


# These reject an optional optimization before producing a result. Ordinary
# SQLite transactions remain valid for the same approved archive. Data/read
# failures, live aliases and result limits are deliberately absent.
FALLBACK_REASONS=frozenset(('PLATFORM_UNSUPPORTED','PRIORITY_UNSUPPORTED',
    'COVERING_INDEX_UNSUPPORTED','SCHEMA_UNSUPPORTED','SIDECAR_UNSUPPORTED',
    'LEASE_UNAVAILABLE','SORT_LIMIT_EXCEEDED'))


def _serial(owned,work,group):
    with contextlib.closing(source.legacy.reader.open_readonly(work/'nt_msg.db',owned._key,owned.api)) as db:
        return historical_query.read(db,group,owned.scope['end_epoch_seconds'],'legacy')


def read(owned,group):
    work=source.legacy.reader.inside(Path(owned.scope['work_dir']),source.ROOT)
    started=time.perf_counter();reason='NOT_SELECTED'
    if work.resolve().is_relative_to(parallel.ARCHIVE_ROOT.resolve()):
        try:
            result,stats=parallel.read(owned,group,strategy='covering_rank')
            owned.history_read_stats={**stats,'mode':'covering_rank','fallback_reason':None}
            return result
        except parallel.Unsupported as error:
            if error.code not in FALLBACK_REASONS:
                source.fail('ARCHIVE_READ_FAILED')
            reason=error.code
    result=_serial(owned,work,group)
    owned.history_read_stats={'mode':'legacy','fallback_reason':reason,'rows':len(result),
        'elapsed_ms':round((time.perf_counter()-started)*1000,3)}
    return result
