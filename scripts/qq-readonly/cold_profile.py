"""Cold initialization stage timings around the unchanged online profiler.

Import/run do not load configuration or open sources themselves. Explicit CLI
uses the existing stdin key/config/reader chain once. Query/index probes use
only the already opened historical connection. No SQL, parameter, index name,
identity, body or error text is emitted. Use a dedicated, nonconcurrent reader.
"""
import contextlib
import json
import re
import sys
import time

import online_source as source
import profile_online


def _phase():
    return {'calls': 0, 'completed': 0, 'failed': 0, 'ms': 0.0}


def empty_initialization():
    plan = {'state': 'not_run', 'rows': 0, 'ms': 0.0,
            **dict.fromkeys(('primary_key_search', 'peer_index_search', 'partition_index_search',
                             'time_index_search', 'full_scan', 'temp_btree'), 0)}
    sql = {**dict.fromkeys(('calls', 'execute_completed', 'execute_failed',
                            'iterate_completed', 'iterate_failed', 'seen_rows', 'unique_rows'), 0),
           'execute_ms': 0.0, 'iterate_ms': 0.0, 'plan': plan,
           'indexes': {'state': 'not_run', 'ms': 0.0, 'index_count': 0, 'columns': []}}
    return {**{name: _phase() for name in (
        'original_group_resolve', 'current_group_resolve', 'historical_null_total')},
        'historical_null_sql': sql}


@contextlib.contextmanager
def _swap(owner, name, replacement):
    original, local = getattr(owner, name), name in vars(owner)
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


def _measure(metric, function, *args, **kwargs):
    metric['calls'] += 1
    start = time.perf_counter()
    try:
        result = function(*args, **kwargs)
    except Exception:
        metric['failed'] += 1
        raise
    else:
        metric['completed'] += 1
        return result
    finally:
        metric['ms'] += _elapsed(start)


def _text(value):
    if type(value) is bytes:
        return value.decode('utf-8', errors='strict')
    if type(value) is not str:
        raise ValueError()
    return value


def _inspect_plan(connection, sql, parameters, result):
    start = time.perf_counter()
    flags = dict.fromkeys(('primary_key_search', 'peer_index_search', 'partition_index_search',
                           'time_index_search', 'full_scan', 'temp_btree'), 0)
    rows = 0
    try:
        for row in connection.execute('EXPLAIN QUERY PLAN ' + sql, parameters):
            rows += 1
            if rows > 64:
                raise ValueError()
            detail = _text(row[3]).upper()
            if len(detail) > 4096:
                raise ValueError()
            constraints = detail[detail.find('('):] if '(' in detail else ''
            constraints = constraints.translate(str.maketrans('', '', '"[]`'))
            search = 'SEARCH ' in detail
            indexed = 'USING INDEX' in detail or 'USING COVERING INDEX' in detail
            current = {'primary_key_search': int(search and (
                'INTEGER PRIMARY KEY' in detail or bool(re.search(r'\b(?:40001|ROWID)\s*(?:=|>|<|IN\b)', constraints)))),
                'peer_index_search': int(search and indexed and bool(re.search(r'\b40021\s*(?:=|>|<|IN\b)', constraints))),
                'partition_index_search': int(search and indexed and bool(re.search(r'\b40027\s*(?:=|>|<|IN\b)', constraints))),
                'time_index_search': int(search and indexed and bool(re.search(r'\b40050\s*(?:=|>|<|IN\b)', constraints))),
                'full_scan': int(bool(re.search(r'\bSCAN\s+(?:TABLE\s+)?GROUP_MSG_TABLE\b', detail))),
                'temp_btree': int('TEMP B-TREE' in detail)}
            if not any(current.values()):
                raise ValueError()
            for name, value in current.items():
                flags[name] |= value
        if not rows:
            raise ValueError()
        result.update(state='available', rows=rows, **flags)
    except Exception:
        result.update(state='unavailable', rows=0, **dict.fromkeys(flags, 0))
    finally:
        result['ms'] += _elapsed(start)


def _inspect_indexes(connection, result):
    start = time.perf_counter()
    columns, count = [], 0
    try:
        for index in connection.execute("PRAGMA index_list('group_msg_table')"):
            count += 1
            if count > 64 or index[2] not in (0, 1) or index[4] not in (0, 1):
                raise ValueError()
            name = _text(index[1])
            for column in connection.execute('SELECT seqno,cid,name,desc,coll,key FROM pragma_index_xinfo(?)', (name,)):
                if len(columns) >= 512 or type(column[0]) is not int or column[0] < 0:
                    raise ValueError()
                raw = _text(column[2]) if column[2] is not None else ''
                numeric = raw if re.fullmatch(r'[0-9]{1,9}', raw) else None
                coll = _text(column[4]).upper() if column[4] is not None else 'unknown'
                if coll not in ('BINARY', 'NOCASE', 'RTRIM', 'unknown'):
                    coll = 'other'
                columns.append({'index': count, 'position': column[0], 'column': numeric,
                                'unique': int(index[2]), 'partial': int(index[4]), 'collation': coll})
        result.update(state='available', index_count=count, columns=columns)
    except Exception:
        result.update(state='unavailable', index_count=0, columns=[])
    finally:
        result['ms'] += _elapsed(start)


class _Cursor:
    def __init__(self, cursor, connection, sql, parameters, state):
        self.cursor, self.connection = iter(cursor), connection
        self.sql, self.parameters, self.state = sql, parameters, state
        self.started, self.finished = None, False

    def __iter__(self):
        return self

    def __next__(self):
        if self.finished:
            raise StopIteration
        if self.started is None:
            self.started = time.perf_counter()
        try:
            row = next(self.cursor)
            if type(row[0]) is not int:
                raise ValueError()
        except StopIteration:
            self.finish(False)
            raise
        except Exception:
            self.finish(True)
            raise
        metric = self.state['initialization']['historical_null_sql']
        metric['seen_rows'] += 1
        self.state['ids'].add(row[0])
        metric['unique_rows'] = len(self.state['ids'])
        return row

    def finish(self, failed):
        if self.finished:
            return
        self.finished = True
        metric = self.state['initialization']['historical_null_sql']
        metric['iterate_failed' if failed else 'iterate_completed'] += 1
        if self.started is not None:
            metric['iterate_ms'] += _elapsed(self.started)
        _inspect(self.connection, self.sql, self.parameters, self.state)
        self.sql = self.parameters = self.cursor = self.connection = None


def _inspect(connection, sql, parameters, state):
    if state['inspected']:
        return
    state['inspected'] = True
    metric = state['initialization']['historical_null_sql']
    _inspect_plan(connection, sql, parameters, metric['plan'])
    _inspect_indexes(connection, metric['indexes'])


class _Connection:
    def __init__(self, connection, original_group, historical, state):
        self.connection, self.historical, self.state = connection, historical, state
        self._cold_original_group = original_group
        self.cursors = []

    def __getattr__(self, name):
        return getattr(self.connection, name)

    def execute(self, sql, parameters=()):
        normalized = sql.upper() if type(sql) is str else ''
        target = (self.historical and self.state['active'] and normalized.startswith('SELECT ')
                  and 'FROM GROUP_MSG_TABLE' in normalized
                  and bool(re.search(r'(?:\[40800\]|"40800"|\b40800)\s+IS\s+NULL', normalized)))
        if not target:
            return self.connection.execute(sql, parameters)
        metric = self.state['initialization']['historical_null_sql']
        metric['calls'] += 1
        start = time.perf_counter()
        try:
            cursor = self.connection.execute(sql, parameters)
        except Exception:
            metric['execute_failed'] += 1
            metric['execute_ms'] += _elapsed(start)
            _inspect(self.connection, sql, parameters, self.state)
            raise
        metric['execute_completed'] += 1
        metric['execute_ms'] += _elapsed(start)
        wrapped = _Cursor(cursor, self.connection, sql, parameters, self.state)
        self.cursors.append(wrapped)
        self.state['cursors'].append(wrapped)
        return wrapped

    def close(self):
        try:
            for cursor in self.cursors:
                cursor.finish(True)
        finally:
            self.connection.close()


def _round_metrics(value):
    if type(value) is dict:
        for key, item in value.items():
            if type(item) is float:
                value[key] = round(item, 3)
            else:
                _round_metrics(item)
    elif type(value) is list:
        for item in value:
            _round_metrics(item)


def run(owned):
    """One original profile call with directly measured cold stages.

    Full iterate wall time includes caller row handling. SQL/index probes run
    after iteration or failure, before closing the historical connection, so
    they do not warm the measured execute/iterate stages. Their overhead is
    included in historical_null_total and separately reported, never inferred
    by subtraction. Caller owns reader close; CLI always closes it.
    """
    initialization = empty_initialization()
    state = {'initialization': initialization, 'active': False, 'inspected': False,
             'ids': set(), 'cursors': []}
    original_open = source.legacy.reader.open_readonly
    original_resolve = source.legacy.qualification.metadata.resolve_group
    original_historical = owned.read_historical_nulls
    record = {'status': 'FAILED', 'error': 'COLD_PROFILE_FAILED', 'sample': None,
              'initialization': initialization}

    def open_readonly(path, *args, **kwargs):
        connection = original_open(path, *args, **kwargs)
        return _Connection(connection, path.name == 'group_info.db', path.name == 'nt_msg.db', state)

    def resolve_group(connection, *args, **kwargs):
        name = 'original_group_resolve' if getattr(connection, '_cold_original_group', False) else 'current_group_resolve'
        return _measure(initialization[name], original_resolve, connection, *args, **kwargs)

    def historical(*args, **kwargs):
        state['active'] = True
        try:
            return _measure(initialization['historical_null_total'], original_historical, *args, **kwargs)
        finally:
            state['active'] = False
            for cursor in state['cursors']:
                cursor.finish(True)

    try:
        with contextlib.ExitStack() as stack:
            stack.enter_context(contextlib.redirect_stdout(profile_online._Sink()))
            stack.enter_context(contextlib.redirect_stderr(profile_online._Sink()))
            stack.enter_context(source.legacy.reader.native_stderr_suppressed())
            stack.enter_context(_swap(source.legacy.reader, 'open_readonly', open_readonly))
            stack.enter_context(_swap(source.legacy.qualification.metadata, 'resolve_group', resolve_group))
            stack.enter_context(_swap(owned, 'read_historical_nulls', historical))
            try:
                record['sample'] = profile_online.profile_refresh(owned)
                record.update(status='OK', error=None)
            except Exception:
                pass
            finally:
                for cursor in state['cursors']:
                    cursor.finish(True)
                source.legacy.preview._clear(getattr(owned, '_last_bundle', None))
                if hasattr(owned, '_last_bundle'):
                    owned._last_bundle = None
    except Exception:
        record.update(status='FAILED', error='COLD_PROFILE_FAILED', sample=None)
    finally:
        state['ids'].clear()
        state['cursors'].clear()
    _round_metrics(initialization)
    return record


def main():
    owned = key = None
    record = {'status': 'FAILED', 'error': 'COLD_PROFILE_FAILED', 'sample': None,
              'initialization': empty_initialization()}
    try:
        with contextlib.redirect_stdout(profile_online._Sink()), contextlib.redirect_stderr(profile_online._Sink()), \
                source.legacy.reader.native_stderr_suppressed():
            try:
                if sys.argv[1:] or sys.stdin.isatty():
                    raise ValueError()
                key = source.legacy.qualification.key_from_stdin(sys.stdin.buffer)
                scope, directory, dll = source.load_config()
                owned = source.OnlineReader(key, scope, directory, dll)
                key = None
                record = run(owned)
            finally:
                key = None
                if owned is not None:
                    owned.close()
    except Exception:
        record.update(status='FAILED', error='COLD_PROFILE_FAILED', sample=None)
    print(json.dumps(record, allow_nan=False))
    return 0 if record['status'] == 'OK' else 1


if __name__ == '__main__':
    raise SystemExit(main())
