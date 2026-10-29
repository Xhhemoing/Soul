"""Admission rules derived only from the append-only production dispatch ledger."""
import json
from pathlib import Path
import time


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
        from eval_common import EvalError
        intents, results = {}, {}
        refused = []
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
                    elif event == 'refused':
                        refused.append(item)
                    else:
                        raise ValueError()
        except (ValueError, TypeError, KeyError, OSError):
            raise EvalError('DISPATCH_LEDGER_INVALID') from None
        types = dict.fromkeys(('timeout', 'connect', 'reset', 'tls', 'other'), 0)
        known_tokens = usage_known = http_200 = streak = failures = 0
        last_failure_id = last_failure_timestamp = None
        auth_reason = None
        for item in [*results.values(), *refused]:
            status, code = item.get('http_status'), str(item.get('code', '')).lower()
            if status in (401, 403):
                auth_reason = auth_reason or f'HTTP_{status}'
            elif code in ('approval_denied', 'approval_required', 'generation_refused', 'stopped_after_refusal'):
                reason = item.get('reason_code')
                auth_reason = auth_reason or (reason if code == 'generation_refused' and reason in ('E1_CROSS_ORIGIN_REDIRECT', 'E1_RESPONSE_TOO_LARGE') else 'APPROVAL_DENIED')
        for item in results.values():
            http_200 += int(item.get('http_status') == 200)
            failed = item.get('code') == 'transport_failed'
            if failed:
                last_failure_id = item['request_id']
                last_failure_timestamp = item.get('timestamp_ms')
                failures += 1
                kind = item.get('transport_type')
                types[kind if kind in types else 'other'] += 1
                streak += 1
            else:
                streak = 0
            usage = item.get('usage') or {}
            total = usage.get('total_tokens')
            if type(total) is not int or total < 0:
                prompt, completion = usage.get('prompt_tokens'), usage.get('completion_tokens')
                total = prompt + completion if all(type(n) is int and n >= 0 for n in (prompt, completion)) else None
            if total is not None:
                known_tokens += total
                usage_known += 1
        reason = auth_reason
        if reason is None and streak >= 3:
            reason = 'CONSECUTIVE_TRANSPORT_FAILURES'
        if reason is None and len(intents) >= 20 and failures / len(intents) > .10:
            reason = 'TRANSPORT_FAILURE_RATE'
        if reason is None and known_tokens >= self.token_limit:
            reason = 'TOKEN_LIMIT'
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
