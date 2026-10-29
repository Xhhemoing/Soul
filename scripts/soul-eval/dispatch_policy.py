"""Admission rules derived only from the append-only production dispatch ledger."""
import json
import math
from pathlib import Path
import time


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


class DispatchPolicy:
    def __init__(self, paths, token_limit=4500000, cooldown_seconds=0, clock=None, sleep=None):
        from eval_common import EvalError
        self.paths = [Path(path).resolve() for path in paths]
        if len(self.paths) != len(set(self.paths)) or type(token_limit) is not int or token_limit <= 0:
            raise EvalError('INVALID_DISPATCH_POLICY')
        self.token_limit = token_limit
        if type(cooldown_seconds) not in (int, float) or not 0 <= cooldown_seconds <= 30:
            raise EvalError('INVALID_DISPATCH_POLICY')
        self.cooldown_seconds = cooldown_seconds
        self.clock, self.sleep = clock or time.time, sleep or time.sleep
        self._cooled_failure_id = None
        self.stop_reason = None

    def snapshot(self):
        from eval_common import EvalError, refusal_reason
        intents, results = {}, {}
        types = dict.fromkeys(('timeout', 'connect', 'reset', 'tls', 'other'), 0)
        known_tokens = usage_known = http_200 = streak = failures = 0
        last_failure_id = last_failure_timestamp = reason = None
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
                    if event == 'dispatch':
                        if request_id in intents:
                            raise ValueError()
                        intents[request_id] = item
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
        except (ValueError, TypeError, KeyError, OSError, OverflowError):
            # The bad suffix still fails closed, but cannot erase a stop
            # already established by the fully validated event prefix.
            self.stop_reason = self.stop_reason or reason
            raise EvalError('DISPATCH_LEDGER_INVALID') from None
        self.stop_reason = self.stop_reason or reason
        return dict(attempts=len(intents), results=len(results), http_200=http_200,
                    transport_failures=failures, transport_types=types, known_tokens=known_tokens,
                    usage_known=usage_known, usage_missing=len(intents)-usage_known,
                    consecutive_transport_failures=streak, stop_reason=self.stop_reason,
                    last_transport_failure_request_id=last_failure_id,
                    last_transport_failure_timestamp_ms=last_failure_timestamp)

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
