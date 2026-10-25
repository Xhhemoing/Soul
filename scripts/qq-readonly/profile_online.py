"""One-refresh timings and fixed plan flags; dedicated local reader only.

No configuration or source is opened by import or profile_refresh. The explicit
CLI uses the existing stdin-key/config/OnlineReader chain for two samples; the
caller retains its original source authorization. No SQL, parameters, index
names, identities, paths, URLs, bodies or native errors enter a record.
Temporary patches are process-local and restored; run with a dedicated reader,
not concurrently with another refresh in the same Python process.
"""
import contextlib
import json
import re
import sys
import time

import fts_projection
import online_source as source
import storage_diagnostics


class ProfileError(Exception):
    pass


class _Sink:
    def write(self, value):
        return len(value)

    def flush(self):
        pass


@contextlib.contextmanager
def _swap(owner, name, replacement):
    original = getattr(owner, name)
    local = name in vars(owner)
    setattr(owner, name, replacement)
    try:
        yield
    finally:
        if local:
            setattr(owner, name, original)
        else:
            delattr(owner, name)


def _elapsed(start):
    return max(0.0, (time.perf_counter() - start) * 1000)


def _counts(value, names):
    if type(value) is not dict:
        return None
    return {name: value[name] for name in names
            if name in value and type(value[name]) is int and 0 <= value[name] <= 100_000}


def _safe_record(bundle):
    summary = source.safe_summary(bundle)
    summary['kind'] = 'online_acquisition'
    comparison_keys = ('original_null_rows', 'online_primary_backfilled_rows',
        'online_still_null_rows', 'identity_conflict_rows', 'not_found_rows',
        'other_unusable_rows', 'matched_cached_candidate_rows')
    fts_keys = ('window_rows', *(reason + '_rows' for reason in fts_projection.REASONS))
    original = bundle.get('fts_source')
    original = original if type(original) is dict else {}
    state = original.get('state')
    if type(state) is not str or state not in (
            'not_requested', 'not_needed', 'no_valid_targets', 'available', 'unavailable', 'limited'):
        state = 'unknown'
    fts = {'state': state,
           'counts': _counts(original.get('counts'), fts_keys),
           'original_counts': _counts(original.get('original_counts'), fts_keys)}
    fts.update(_counts(original, ('window_projection_rows', 'original_total_rows', 'original_eligible_rows')))
    quote = bundle.get('quote_projection')
    quote = quote if type(quote) is dict else {}
    quote_state = quote.get('state')
    if quote_state not in ('available','not_needed','unavailable','limited'):
        quote_state='not_requested'
    return {'status': 'OK', 'summary': summary,
            'storage': _counts(bundle.get('storage_diagnostics'),
                ('window_rows', *(reason + '_rows' for reason in storage_diagnostics.REASONS))),
            'comparison': _counts(bundle.get('historical_null_comparison'), comparison_keys),
            'cache': _counts(bundle.get('cache_candidates'), ('attempted', 'matched_cache_copy', 'unavailable')),
            'fts': fts,
            'quote_projection': {'state':quote_state, **(_counts(quote,
                ('candidate_rows','matched_rows','unavailable_rows','ambiguous_rows','historical_rows')) or {})}}


def _measure(original, metric, *, rows=False):
    def wrapped(*args, **kwargs):
        metric['calls'] += 1
        start = time.perf_counter()
        try:
            result = original(*args, **kwargs)
            if rows and type(result) in (list, tuple):
                metric['rows'] += len(result)
            return result
        finally:
            metric['ms'] += _elapsed(start)
    return wrapped


def _plan_metric():
    return dict.fromkeys(('samples', 'primary_key_search', 'partition_index_search',
                          'full_scan', 'temp_btree', 'unavailable', 'rows'), 0) | {'ms': 0.0}


class _PlanConnection:
    def __init__(self, connection, queries, plans, table='GROUP_MSG_FTS'):
        self.connection, self.queries, self.plans = connection, queries, plans
        self.table=table

    def __getattr__(self, name):
        return getattr(self.connection, name)

    def execute(self, sql, parameters=()):
        label = self.queries.pop(sql, None)
        if label is not None and not self.plans[label]['samples']:
            metric = self.plans[label]
            metric['samples'] = 1
            start = time.perf_counter()
            try:
                for row in self.connection.execute('EXPLAIN QUERY PLAN ' + sql, parameters):
                    metric['rows'] += 1
                    if metric['rows'] > 64:
                        raise ValueError()
                    detail = row[3]
                    if type(detail) is bytes:
                        detail = detail.decode('utf-8', errors='strict')
                    if type(detail) is not str or len(detail) > 4096:
                        raise ValueError()
                    detail = detail.upper()
                    constraints = detail[detail.find('('):] if '(' in detail else ''
                    constraints = constraints.translate(str.maketrans('', '', '"[]`'))
                    searching = 'SEARCH ' in detail
                    primary = int(searching and (
                        'INTEGER PRIMARY KEY' in detail or bool(re.search(
                            r'\b(?:40001|ROWID)\s*(?:=|>|<|IN\b)', constraints))))
                    partition = int(searching and
                        ('USING INDEX' in detail or 'USING COVERING INDEX' in detail) and
                        bool(re.search(r'\b40027\s*(?:=|>|<|IN\b)', constraints)))
                    scan = int(bool(re.search(r'\bSCAN\s+(?:TABLE\s+)?'+self.table+r'\b', detail)))
                    temporary = int('TEMP B-TREE' in detail)
                    if not any((primary, partition, scan, temporary)):
                        raise ValueError()
                    metric['primary_key_search'] |= primary
                    metric['partition_index_search'] |= partition
                    metric['full_scan'] |= scan
                    metric['temp_btree'] |= temporary
                if not metric['rows']:
                    raise ValueError()
            except Exception:
                for key in ('primary_key_search', 'partition_index_search', 'full_scan', 'temp_btree', 'rows'):
                    metric[key] = 0
                metric['unavailable'] = 1
            finally:
                metric['ms'] += _elapsed(start)
        return self.connection.execute(sql, parameters)


def profile_refresh(owned):
    """Measure exactly one refresh; return safe copies and clear its bundle.

    total_ms measures the refresh including instrumentation/EXPLAIN overhead;
    each plan has its separate ms, which is excluded from the fts function ms.
    Connection-open timing stops at context entry, excluding use and close.
    """
    timings = {'total_ms': 0.0,
        'connection_open': {name: {'calls': 0, 'ms': 0.0}
                            for name in ('group_info', 'nt_msg', 'group_msg_fts')},
        'select_rows': {'calls': 0, 'ms': 0.0, 'rows': 0},
        'select_by_kind':{name:{'calls':0,'ms':0.0,'rows':0} for name in ('historical_ids','window')},
        **{name: {'calls': 0, 'ms': 0.0} for name in ('storage', 'cached_candidates', 'fts')}}
    plans = {name:_plan_metric() for name in ('metadata','text','historical_ids','window')}
    original_connect = owned.connect
    original_legacy_open = source.legacy.reader.open_readonly
    original_fts, original_query = fts_projection.read_fts_projections, fts_projection._query
    labels = {'group_info.db': 'group_info', 'nt_msg.db': 'nt_msg', 'group_msg_fts.db': 'group_msg_fts'}
    bundle = None
    original_select=source._select_rows

    def measured_select(connection,*args,**kwargs):
        label='historical_ids' if kwargs.get('identities') is not None else 'window'
        metric=timings['select_by_kind'][label]
        class SelectConnection:
            def execute(self,sql,parameters=()):
                queries={sql:label} if sql.startswith('SELECT ') and 'FROM group_msg_table' in sql else {}
                return _PlanConnection(connection,queries,plans,'GROUP_MSG_TABLE').execute(sql,parameters)
        metric['calls']+=1;start=time.perf_counter()
        try:
            rows=original_select(SelectConnection(),*args,**kwargs)
            metric['rows']+=len(rows)
            return rows
        finally:metric['ms']+=_elapsed(start)

    def legacy_open(path, *args, **kwargs):
        if not isinstance(path, source.Path) or path.name not in labels:
            raise ProfileError('PROFILE_FAILED')
        metric = timings['connection_open'][labels[path.name]]
        metric['calls'] += 1
        start = time.perf_counter()
        try:
            return original_legacy_open(path, *args, **kwargs)
        finally:
            metric['ms'] += _elapsed(start)

    @contextlib.contextmanager
    def connect(name):
        if type(name) is not str or name not in labels:
            raise ProfileError('PROFILE_FAILED')
        metric = timings['connection_open'][labels[name]]
        metric['calls'] += 1
        start, opened = time.perf_counter(), False
        try:
            with original_connect(name) as connection:
                metric['ms'] += _elapsed(start)
                opened = True
                yield connection
        finally:
            if not opened:
                metric['ms'] += _elapsed(start)

    def measured_fts(connection, targets):
        metric = timings['fts']
        metric['calls'] += 1
        before = sum(plan['ms'] for plan in plans.values())
        start, queries = time.perf_counter(), {}

        def query(ids, *, text, **options):
            sql = original_query(ids, text=text, **options)
            label = 'text' if text else 'metadata'
            if not plans[label]['samples']:
                queries[sql] = label
            return sql

        try:
            with _swap(fts_projection, '_query', query):
                return original_fts(_PlanConnection(connection, queries, plans), targets)
        finally:
            queries.clear()
            plan_ms = sum(plan['ms'] for plan in plans.values()) - before
            metric['ms'] += max(0.0, _elapsed(start) - plan_ms)

    try:
        with contextlib.ExitStack() as stack:
            stack.enter_context(contextlib.redirect_stdout(_Sink()))
            stack.enter_context(contextlib.redirect_stderr(_Sink()))
            stack.enter_context(source.legacy.reader.native_stderr_suppressed())
            stack.enter_context(_swap(source.legacy.reader, 'open_readonly', legacy_open))
            stack.enter_context(_swap(owned, 'connect', connect))
            stack.enter_context(_swap(source,'_select_rows',measured_select))
            for name, label, rows in (('_select_rows', 'select_rows', True),
                                     ('_storage', 'storage', False),
                                     ('_cached_candidates', 'cached_candidates', False)):
                stack.enter_context(_swap(source, name, _measure(getattr(source, name), timings[label], rows=rows)))
            stack.enter_context(_swap(fts_projection, 'read_fts_projections', measured_fts))
            start = time.perf_counter()
            try:
                bundle = owned.refresh()
            finally:
                timings['total_ms'] = _elapsed(start)
            record = _safe_record(bundle)
            record.update(timings=timings, plans=plans)
        for metric in [*timings['connection_open'].values(), timings['select_rows'],
                       *timings['select_by_kind'].values(),timings['storage'], timings['cached_candidates'], timings['fts'], *plans.values()]:
            metric['ms'] = round(metric['ms'], 3)
        timings['total_ms'] = round(timings['total_ms'], 3)
        return record
    except Exception:
        raise ProfileError('PROFILE_FAILED') from None
    finally:
        try:
            source.legacy.preview._clear(bundle)
            retained = getattr(owned, '_last_bundle', None)
            source.legacy.preview._clear(retained)
            if hasattr(owned, '_last_bundle'):
                owned._last_bundle = None
        except Exception:
            raise ProfileError('PROFILE_FAILED') from None
        finally:
            bundle = retained = None


def main():
    owned = key = None
    try:
        with contextlib.redirect_stdout(_Sink()), contextlib.redirect_stderr(_Sink()), \
                source.legacy.reader.native_stderr_suppressed():
            try:
                if sys.argv[1:] not in ([],['--with-sources']) or sys.stdin.isatty():
                    raise ProfileError('PROFILE_FAILED')
                key = source.legacy.qualification.key_from_stdin(sys.stdin.buffer)
                scope, directory, dll = source.load_config()
                owned = source.OnlineReader(key, scope, directory, dll)
                key = None
                samples = [profile_refresh(owned) for _ in range(2)]
                extra=None
                if sys.argv[1:]==['--with-sources']:
                    import missing_metadata
                    with owned.connect('nt_msg.db') as db:
                        db.execute('BEGIN')
                        try:extra=missing_metadata.local_sources(db,owned.approved_group,owned.historical_nulls)
                        finally:db.execute('ROLLBACK')
            finally:
                key = None
                if owned is not None:
                    owned.close()
        data={'status': 'OK', 'samples': samples}
        if sys.argv[1:]==['--with-sources']:data['sources']=extra
        payload = json.dumps(data, allow_nan=False)
    except Exception:
        print(json.dumps({'status': 'FAILED', 'error': 'PROFILE_FAILED'}))
        return 1
    print(payload)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
