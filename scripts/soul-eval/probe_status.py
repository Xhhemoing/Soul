"""P1's two explicitly authorized synthetic probes, never a batch retry.

Each model is attempted once through the same production bridge, sequentially,
with the same named credential. Only metadata is saved. The caller must finish
P0 independent review before invoking this entry on the real endpoint.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from eval_common import ENDPOINT, GENERATOR, JUDGE, EvalError, private_directory, write_json


def probe(command, key_env, out, invoke=subprocess.run):
    statuses = []
    for operation, model in (('draft', GENERATOR), ('judge', JUDGE)):
        request = {'id': 'p1-' + operation, 'operation': operation, 'model': model, 'endpoint': ENDPOINT,
                   'api_key_env': key_env, 'audit_path': str(out / 'dispatch.jsonl'), 'variant': 'V2',
                   'approval': {'confirmed': True}, 'case': {'as_of': 20, 'contact_id': 'synthetic',
                   'context': [{'message_id': 'm_synthetic', 'contact_id': 'synthetic', 'timestamp': 10,
                                'is_owner': False, 'text': '周末要不要一起去图书馆？'}]},
                   'history': [], 'payload': {'task': 'verify_qa_answer', 'data': {'text': '合成测试'},
                                             'rubric': '返回 supported 布尔值。'}}
        completed = invoke(command, input=json.dumps(request, ensure_ascii=False) + '\n',
                           capture_output=True, text=True, encoding='utf-8', timeout=150, check=False)
        response = json.loads(completed.stdout)
        failure = response.get('error') or {}
        status = response.get('http_status') or failure.get('http_status')
        statuses.append({'model': model, 'http_status': status,
                         'code': failure.get('code'), 'ok': response.get('ok') is True})
        # Generator first permits the judge-only comparison without dispatching
        # anything after an observed authentication or approval failure.
        if not response.get('ok'):
            break
    return statuses


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bridge-command', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--key-env', default='XHH_API_KEY')
    args = parser.parse_args()
    try:
        if not os.environ.get(args.key_env):
            raise EvalError('KEY_ENV_UNAVAILABLE')
        command = json.loads(args.bridge_command)
        if not isinstance(command, list) or not command or not all(isinstance(item, str) for item in command):
            raise EvalError('INVALID_BRIDGE_COMMAND')
        out = private_directory(args.out)
        if any((out / name).exists() for name in ('dispatch.jsonl', 'p1-status.json')):
            raise EvalError('OUTPUT_EXISTS')
        statuses = probe(command, args.key_env, out)
        write_json(out / 'p1-status.json', statuses)
        print(json.dumps(statuses))
        return 0 if len(statuses) == 2 and all(row['ok'] for row in statuses) else 2
    except (EvalError, OSError, ValueError, subprocess.TimeoutExpired):
        print('P1_STATUS_UNAVAILABLE', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
