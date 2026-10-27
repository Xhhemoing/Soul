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
