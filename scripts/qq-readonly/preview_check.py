"""Actual loopback check of prefetch reuse; dedicated diagnostic process only.

run() redirects process-global stdout/stderr while its server thread runs.
Never run it alongside unrelated work in the same process. READY capability
passes only through a bounded in-memory queue; it and response bodies are not
returned, logged or persisted. The caller retains ownership of reader close.
"""
import contextlib
import http.client
import json
import queue
import re
import socket
import threading
import time
from urllib.parse import urlsplit

import online_source as source


TTL_SECONDS = 40
HTTP_TIMEOUT = 45
MAX_RESPONSE_BYTES = 64 * 1024 * 1024


class PreviewCheckError(Exception):
    pass


class _Sink:
    def write(self, value):
        return len(value)

    def flush(self):
        pass


class _Output(_Sink):
    def __init__(self, events):
        self.events, self.buffer = events, ''
        self.lock = threading.Lock()

    def write(self, value):
        with self.lock:
            self.buffer += value
            while '\n' in self.buffer:
                line, self.buffer = self.buffer.split('\n', 1)
                if len(line) > 8192:
                    continue
                try:
                    item = json.loads(line)
                    if type(item) is dict and item.get('status') in ('READY', 'CLOSED'):
                        self.events.put_nowait(item)
                except (ValueError, queue.Full):
                    pass
            if len(self.buffer) > 8192:
                self.buffer = ''
        return len(value)


def _capability(value):
    if type(value) is not str:
        raise ValueError()
    parsed = urlsplit(value)
    if (parsed.scheme != 'http' or parsed.hostname != '127.0.0.1'
            or parsed.username is not None or parsed.password is not None
            or parsed.query or parsed.fragment or not parsed.port
            or not re.fullmatch(r'/[A-Za-z0-9_-]{40,128}/', parsed.path)):
        raise ValueError()
    origin = 'http://127.0.0.1:' + str(parsed.port)
    if parsed.netloc != '127.0.0.1:' + str(parsed.port):
        raise ValueError()
    return parsed.port, parsed.path, origin


def _request(port, path, origin, *, close=False):
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=HTTP_TIMEOUT)
    payload = raw = None
    try:
        connection.request('POST' if close else 'GET', path + ('close' if close else 'data'),
                           headers={'Origin': origin})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError()
        if close:
            response.read(1025)
            return None
        raw = response.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError()
        payload = json.loads(raw)
        if type(payload) is not dict or type(payload.get('bundle')) is not dict:
            raise ValueError()
        return source.safe_summary(payload['bundle'])['window_rows']
    finally:
        source.legacy.preview._clear(payload)
        raw = payload = None
        connection.close()


def _elapsed(start):
    return round(max(0.0, (time.perf_counter() - start) * 1000), 3)


def run(owned):
    """Prefetch once, verify first/second GET behavior, close, and join.

    TTL starts in serve_bundle after prefetch, not at run entry. Cleanup waits
    for the server thread to exit so it cannot retain the reader/capability.
    Existing SQL deadlines and server TTL bound ordinary failure cleanup; an
    arbitrarily hung custom refresh requires terminating this dedicated process.
    """
    events = queue.Queue(maxsize=8)
    output = _Output(events)
    bundle = thread = None
    port = path = origin = None
    record = None
    closed = failed = False
    state = {'refresh_calls': 0, 'server_failed': False}
    lock = threading.Lock()
    join_ms = 0.0

    def refresh():
        with lock:
            state['refresh_calls'] += 1
        return owned.refresh()

    def serve():
        try:
            source.legacy.preview.serve_bundle(bundle, TTL_SECONDS, refresh=refresh,
                summary_validator=source.safe_summary, use_initial_bundle=True)
        except Exception:
            state['server_failed'] = True
            try:
                events.put_nowait({'status': 'FAILED'})
            except queue.Full:
                pass

    try:
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(_Sink()), \
                source.legacy.reader.native_stderr_suppressed():
            try:
                started = time.perf_counter()
                bundle = owned.refresh()
                prefetch_ms = _elapsed(started)
                source.safe_summary(bundle)
                thread = threading.Thread(target=serve, name='preview-check-server')
                thread.start()
                ready = events.get(timeout=5)
                if ready.get('status') != 'READY':
                    raise ValueError()
                source.safe_summary({'summary': ready.get('summary')})
                port, path, origin = _capability(ready.get('url'))
                ready.clear()
                started = time.perf_counter()
                first_rows = _request(port, path, origin)
                first_ms = _elapsed(started)
                with lock:
                    first_calls = state['refresh_calls']
                if first_calls != 0:
                    raise ValueError()
                started = time.perf_counter()
                second_rows = _request(port, path, origin)
                second_ms = _elapsed(started)
                with lock:
                    second_calls = state['refresh_calls']
                if second_calls != 1:
                    raise ValueError()
                started = time.perf_counter()
                _request(port, path, origin, close=True)
                close_ms = _elapsed(started)
                closed = True
                record = {'state': 'verified', 'prefetch_ms': prefetch_ms,
                    'first_get_ms': first_ms, 'second_get_ms': second_ms, 'close_ms': close_ms,
                    'first_refresh_calls': first_calls, 'second_refresh_calls': second_calls,
                    'total_refresh_calls': second_calls, 'first_rows': first_rows,
                    'second_rows': second_rows}
            except Exception:
                failed = True
            finally:
                if thread is not None:
                    if thread.is_alive() and not closed and port is not None:
                        try:
                            _request(port, path, origin, close=True)
                        except Exception:
                            pass
                    started = time.perf_counter()
                    thread.join()
                    join_ms = _elapsed(started)
                source.legacy.preview._clear(bundle)
                source.legacy.preview._clear(getattr(owned, '_last_bundle', None))
                if hasattr(owned, '_last_bundle'):
                    owned._last_bundle = None
                while not events.empty():
                    item = events.get_nowait()
                    item.clear()
                output.buffer = ''
        if failed or record is None or state['server_failed'] or bundle != {} or thread.is_alive():
            raise ValueError()
        # Verify the listener socket was actually closed; never send another
        # HTTP request or read content if the ephemeral port has been reused.
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=0.2):
                raise ValueError()
        except OSError:
            pass
        record.update(join_ms=join_ms, bundle_cleared=1, listener_exited=1)
        return record
    except Exception:
        raise PreviewCheckError('PREVIEW_CHECK_FAILED') from None
    finally:
        bundle = thread = port = path = origin = None
