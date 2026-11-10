"""Synthetic tests: no QQ, credentials, endpoints or Cargo are accessed."""
import importlib
import json
from pathlib import Path
import random
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent))


def module(name):
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError:
        return None


# The start of a script that stands in for the bridge. Like the real one it
# answers the offline prepare itself, and `answer` repeats the completion limit
# a request named. The script goes on below this text, with the request in
# `r`, only for a request that is not a prepare.
FAKE_BRIDGE = '''import json,sys
r=json.loads(sys.stdin.readline())
if r.get('prepare'):
    print(json.dumps({'id':r['id'],'ok':True,'prepared':True,'dispatched':False,'reservation_tokens':1,'completion_limit':r['completion_limit']}))
    sys.exit(0)
def answer(value):
    print(json.dumps(value|({'completion_limit':r['completion_limit']} if 'completion_limit' in r else {})))
'''


class FakeBridgeProcesses:
    """In place of subprocess.Popen: one bridge process per call, none of them real.

    It answers the offline prepare itself and gives every other request to a
    process made by `process`, repeating the completion limit in that answer as
    the real bridge does. `requests` keeps each request with the names of the
    environment variables its process was given, never their values, so a
    failed assertion cannot print them; `started` counts the requests that were
    not a prepare.
    """

    def __init__(self, process, tokens=1, prepares=True, repeats_limit=True, fails_to_start=False):
        self.process, self.tokens, self.prepares, self.repeats_limit = process, tokens, prepares, repeats_limit
        self.fails_to_start, self.requests, self.started, self.killed = fails_to_start, [], 0, 0

    def __call__(self, command, **kwargs):
        owner, environment = self, kwargs.get('env')
        # Only a prepare is given an environment of its own (one without the key).
        if self.fails_to_start and environment is None:
            raise OSError()
        names = None if environment is None else sorted(environment)

        class Process:
            returncode = 0

            def communicate(self, request=None, timeout=None):
                if request is None:
                    return '', ''
                frame = json.loads(request)
                owner.requests.append((frame, names))
                if frame.get('prepare') and owner.prepares:
                    return json.dumps({'id': frame['id'], 'ok': True, 'prepared': True, 'dispatched': False,
                                       'reservation_tokens': owner.tokens, 'completion_limit': frame['completion_limit']}) + '\n', ''
                owner.started += not frame.get('prepare')
                inner = owner.process()
                stdout, stderr = inner.communicate(request, timeout=timeout)
                self.returncode = inner.returncode
                try:
                    value = json.loads(stdout)
                except ValueError:
                    return stdout, stderr
                if owner.repeats_limit and not frame.get('prepare') and isinstance(value, dict) and 'completion_limit' in frame:
                    stdout = json.dumps(value | {'completion_limit': frame['completion_limit']}) + '\n'
                return stdout, stderr

            def kill(self):
                owner.killed += 1

        return Process()


def synthetic_messages():
    # Start from the committed exporter fixture; extend its synthetic people only.
    fixture = Path(__file__).parents[2] / 'fixtures/synthetic-qq/expected.jsonl'
    rows = [json.loads(line) for line in fixture.read_text(encoding='utf-8').splitlines()][1:]
    sample = rows[0]
    from datetime import datetime, timezone
    output = []
    for index in range(120):
        item = dict(sample)
        item.update(id=str(index + 1), occurred_at=datetime.fromtimestamp(1700000000 + index * 60, timezone.utc).isoformat().replace('+00:00', 'Z'),
                    sender_scope='self' if index % 2 else 'third_party',
                    sender_id='owner' if index % 2 else 'peer', text=f'请记得任务{index}？' if not index % 2 else f'好的任务{index}')
        output.append(item)
    return importlib.import_module('eval_common').normalize_messages(output)
