"""Admission rules derived from the append-only production dispatch ledger.

A request can reserve tokens before it is sent. The bridge writes the
reservation on the request's dispatch line, and it counts against the limit
until a result line brings the known usage: an answer still in flight, one
whose usage never came back and one left behind by a crashed process all keep
their full hold.

A request written to the ledger without a reservation (an older bridge, or a
tool outside this folder) counts once its usage is known. While it is not,
nothing bounds what it cost, so a ledger that ends with one stops the run
(UNRESERVED_DISPATCH): such a ledger cannot be continued.

Limits of this accounting:
- The hold is an estimate: the bytes of the request, the completion limit and
  a fixed margin. Usage reported above it stops the run after the fact.
- A reservation that does not fit stops this policy object for good. The stop
  is not written to the ledger, so a later process on the same ledger starts
  from what the ledger holds.
- One process per ledger. A reservation not yet in the ledger is known only to
  the process that took it; two processes can each admit a request that
  together pass the limit, and only the ledger rule stops them afterwards.
"""
import json
import math
from pathlib import Path
import re
import threading
import time

# The same shape the bridge accepts, so an id can never carry prose into the ledger.
RESERVATION_ID = re.compile(r'[A-Za-z0-9_.+-]{1,100}')
# D124: no run may be given more than this. A caller may ask for less.
RUN_TOKEN_LIMIT = 3000000


def _usage_total(usage):
    if usage is None:
        return None
    if not isinstance(usage, dict):
        raise ValueError()
    for key in ('total_tokens', 'prompt_tokens', 'completion_tokens'):
        value = usage.get(key)
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError()
    for key in ('prompt_tokens_details', 'completion_tokens_details'):
        details = usage.get(key)
        if details is not None:
            if not isinstance(details, dict):
                raise ValueError()
            for name in ('cached_tokens', 'reasoning_tokens', 'accepted_prediction_tokens', 'rejected_prediction_tokens'):
                value = details.get(name)
                if value is not None and (type(value) is not int or value < 0):
                    raise ValueError()
    total = usage.get('total_tokens')
    if total is not None:
        return total
    prompt, completion = usage.get('prompt_tokens'), usage.get('completion_tokens')
    return prompt + completion if prompt is not None and completion is not None else None


def _validate_metadata(item):
    if not isinstance(item, dict):
        raise ValueError()
    for key in ('code', 'reason_code', 'transport_type'):
        if item.get(key) is not None and not isinstance(item[key], str):
            raise ValueError()
    for key in ('http_status', 'status'):
        value = item.get(key)
        if value is not None and (type(value) is not int or not 100 <= value <= 599):
            raise ValueError()
    for key in ('timestamp_ms', 'elapsed_ms'):
        value = item.get(key)
        if value is not None and (type(value) not in (int, float) or value < 0 or not math.isfinite(value)):
            raise ValueError()
    return _usage_total(item.get('usage'))


def _reservation(item):
    """(id, tokens) from a dispatch line, or None for a request sent without one."""
    name, tokens = item.get('reservation_id'), item.get('reserved_tokens')
    if name is None and tokens is None:
        return None
    if not isinstance(name, str) or not RESERVATION_ID.fullmatch(name) or type(tokens) is not int or tokens <= 0:
        raise ValueError()
    return name, tokens


class DispatchPolicy:
    def __init__(self, paths, token_limit=RUN_TOKEN_LIMIT, cooldown_seconds=0, clock=None, sleep=None):
        from eval_common import EvalError
        self.paths = [Path(path).resolve() for path in paths]
        if len(self.paths) != len(set(self.paths)) or type(token_limit) is not int or not 0 < token_limit <= RUN_TOKEN_LIMIT:
            raise EvalError('INVALID_DISPATCH_POLICY')
        self.token_limit = token_limit
        if type(cooldown_seconds) not in (int, float) or not 0 <= cooldown_seconds <= 30:
            raise EvalError('INVALID_DISPATCH_POLICY')
        self.cooldown_seconds = cooldown_seconds
        self.clock, self.sleep = clock or time.time, sleep or time.sleep
        self._cooled_failure_id = None
        self.stop_reason = None
        # Reservations this process has taken for requests whose bridge process
        # has not ended. One that reaches the ledger is counted there, not twice.
        self._lock = threading.RLock()
        self._pending = {}

    def snapshot(self):
        return self._scan()[0]

    def _scan(self):
        """The public statistics, and every reservation id a dispatch line has used."""
        from eval_common import EvalError, refusal_reason
        intents, results = {}, {}
        types = dict.fromkeys(('timeout', 'connect', 'reset', 'tls', 'other'), 0)
        known_tokens = usage_known = http_200 = streak = failures = held = 0
        last_failure_id = last_failure_timestamp = reason = None
        holds, ledger_ids = {}, set()
        # Requests sent without a reservation whose usage is not known.
        unbounded = set()
        # Taken before the ledger is read. A reservation is released only after
        # its bridge process ended, so one missing here is already in the ledger
        # if it was sent; read the other way round, it could be in neither.
        with self._lock:
            pending = dict(self._pending)
        try:
            for index, path in enumerate(self.paths):
                if not path.exists():
                    if index != len(self.paths) - 1:
                        raise ValueError()
                    continue
                for line in path.read_text(encoding='utf-8').splitlines():
                    if not line.strip():
                        continue
                    item = json.loads(line)
                    total = _validate_metadata(item)
                    request_id = item['request_id']
                    if not isinstance(request_id, str) or not request_id:
                        raise ValueError()
                    event = item.get('event')
                    over_reservation = False
                    if event == 'dispatch':
                        if request_id in intents:
                            raise ValueError()
                        intents[request_id] = item
                        reservation = _reservation(item)
                        if reservation is None:
                            unbounded.add(request_id)
                        else:
                            if reservation[0] in ledger_ids:
                                raise ValueError()
                            ledger_ids.add(reservation[0])
                            holds[request_id] = reservation[1]
                            held += reservation[1]
                    elif event == 'result':
                        if request_id in results or request_id not in intents:
                            raise ValueError()
                        results[request_id] = item
                        http_200 += int(item.get('http_status') == 200)
                        if (item.get('code') or '').lower() == 'transport_failed':
                            last_failure_id = request_id
                            last_failure_timestamp = item.get('timestamp_ms')
                            failures += 1
                            kind = item.get('transport_type')
                            types[kind if kind in types else 'other'] += 1
                            streak += 1
                        else:
                            streak = 0
                        if total is not None:
                            known_tokens += total
                            usage_known += 1
                            unbounded.discard(request_id)
                            # Known usage takes the place of what the request held.
                            if request_id in holds:
                                hold = holds.pop(request_id)
                                held -= hold
                                over_reservation = total > hold
                    elif event == 'refused':
                        pass  # A pre-dispatch refusal need not have an intent.
                    else:
                        raise ValueError()
                    # Paths are inherited-run order and lines are append order.
                    # Once any prefix stops, a late result or new in-flight
                    # intent cannot clear or replace that first stopping basis.
                    if reason is None:
                        reason = refusal_reason(item)
                        if reason is None and streak >= 3:
                            reason = 'CONSECUTIVE_TRANSPORT_FAILURES'
                        if reason is None and len(intents) >= 20 and failures / len(intents) > .10:
                            reason = 'TRANSPORT_FAILURE_RATE'
                        if reason is None and known_tokens >= self.token_limit:
                            reason = 'TOKEN_LIMIT'
                        # A reservation is meant to be an upper bound. Once one
                        # was not, the holds no longer bound what the run costs.
                        if reason is None and over_reservation:
                            reason = 'USAGE_EXCEEDED_RESERVATION'
                        if reason is None and known_tokens + held > self.token_limit:
                            reason = 'TOKEN_LIMIT'
            # Asked of the ledger as a whole, once every line is read: usage
            # that arrives on a later line makes the request known. It never
            # replaces a stop an earlier line already gave.
            if reason is None and unbounded:
                reason = 'UNRESERVED_DISPATCH'
        except (ValueError, TypeError, KeyError, OSError, OverflowError):
            # The bad suffix still fails closed, but cannot erase a stop
            # already established by the fully validated event prefix.
            self._remember(reason)
            raise EvalError('DISPATCH_LEDGER_INVALID') from None
        stop = self._remember(reason)
        reserved = held + sum(tokens for name, tokens in pending.items() if name not in ledger_ids)
        return dict(attempts=len(intents), results=len(results), http_200=http_200,
                    transport_failures=failures, transport_types=types, known_tokens=known_tokens,
                    reserved_tokens=reserved, occupied_tokens=known_tokens + reserved,
                    usage_known=usage_known, usage_missing=len(intents)-usage_known,
                    consecutive_transport_failures=streak, stop_reason=stop,
                    last_transport_failure_request_id=last_failure_id,
                    last_transport_failure_timestamp_ms=last_failure_timestamp), ledger_ids

    def _remember(self, reason):
        # A refused reservation is a stop only this object knows. Read and
        # write under the lock, so a scan that began before the refusal
        # cannot write back the "not stopped" it read.
        with self._lock:
            self.stop_reason = self.stop_reason or reason
            return self.stop_reason

    def reserve(self, reservation_id, tokens):
        """Hold `tokens` for one request before it is sent, or stop the run.

        The request is refused, and the run stopped for good, when what is
        already known, everything still held and this request together would
        pass the limit.
        """
        from eval_common import EvalError, StopEgress
        with self._lock:
            stats, in_ledger = self._scan()
            if stats['stop_reason']:
                raise StopEgress(stats['stop_reason'])
            if (not isinstance(reservation_id, str) or not RESERVATION_ID.fullmatch(reservation_id)
                    or type(tokens) is not int or tokens <= 0
                    or reservation_id in self._pending or reservation_id in in_ledger):
                raise EvalError('INVALID_RESERVATION')
            if stats['occupied_tokens'] + tokens > self.token_limit:
                self.stop_reason = 'TOKEN_LIMIT'
                raise StopEgress('TOKEN_LIMIT')
            self._pending[reservation_id] = tokens

    def release(self, reservation_id):
        """This request's bridge process has ended; from here only the ledger speaks for it.

        A request that was refused before its dispatch line holds nothing any
        more. One that was sent keeps its hold in the ledger until its usage is known.
        """
        with self._lock:
            self._pending.pop(reservation_id, None)

    def cooldown_remaining(self, stats):
        failure = stats['last_transport_failure_request_id']
        if not failure or failure == self._cooled_failure_id or not self.cooldown_seconds:
            return 0.0
        timestamp = stats['last_transport_failure_timestamp_ms']
        if type(timestamp) not in (int, float):
            return float(self.cooldown_seconds)
        return min(float(self.cooldown_seconds), max(0.0, self.cooldown_seconds - (self.clock() - timestamp / 1000)))

    def before_dispatch(self, wait=True):
        from eval_common import StopEgress
        while True:
            stats = self.snapshot()
            if stats['stop_reason']:
                raise StopEgress(stats['stop_reason'])
            remaining = self.cooldown_remaining(stats)
            stats['cooldown_remaining_seconds'] = remaining
            if not remaining or not wait:
                return stats
            self.sleep(remaining)
            self._cooled_failure_id = stats['last_transport_failure_request_id']
            # Refusal, budget or a newer failure can arrive during the wait.

    def before_case(self):
        return self.before_dispatch()
