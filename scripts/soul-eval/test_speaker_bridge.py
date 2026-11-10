"""Production Rust redactor + E1 through synthetic loopback, no real endpoint."""
import copy
import http.server
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

BRIDGE = Path(__file__).resolve().parents[2] / 'target/debug/examples/soul_eval_bridge.exe'
BASE = Path(tempfile.gettempdir())


class SpeakerBridgeTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(prefix='speaker-synthetic-', dir=BASE)
        self.addCleanup(self.folder.cleanup)
        self.audit = Path(self.folder.name) / 'audit.jsonl'
        self.observed = []
        observed = self.observed

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                observed.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                body = json.dumps({'choices': [{'message': {'content': '好呀'}}],
                                   'usage': {'prompt_tokens': 1, 'completion_tokens': 1,
                                             'total_tokens': 2}}).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.endpoint = f'http://127.0.0.1:{server.server_port}'

    def request(self):
        messages = [('source_private_a', False, '合成人名 alice@example.com 一起吃饭吗'),
                    ('source_private_b', True, '好呀'), ('source_private_c', False, '我也去'),
                    ('source_private_d', False, '那就六点'), ('source_private_e', True, '好的')]
        # Every request carries a limit and a hold larger than any of these bodies needs, so
        # what a test refuses is refused for its own reason and not for lacking them.
        return {'id': 'synthetic-speaker', 'operation': 'draft', 'variant': 'V3',
                'completion_limit': 2048, 'reservation': {'id': 'synthetic-speaker-hold', 'tokens': 1000000},
                'model': 'gpt-6.1-sol', 'endpoint': self.endpoint,
                'audit_path': str(self.audit), 'api_key_env': 'SYNTHETIC_SPEAKER_KEY',
                'approval': {'confirmed': True}, 'identifiers': {'names': ['合成人名']},
                'case': {'contact_id': 'synthetic-contact', 'as_of': 10,
                         'context': [{'message_id': mid, 'contact_id': 'synthetic-contact',
                                      'timestamp': i + 1, 'is_owner': owner, 'text': text}
                                     for i, (mid, owner, text) in enumerate(messages)]},
                'history': [], 'payload': {'speaker_ids': dict(zip(
                    [mid for mid, _, _ in messages],
                    ['speaker_a', 'speaker_b', 'speaker_c', 'speaker_a', 'speaker_b']))}}

    def call(self, request):
        with patch.dict(os.environ, {'SYNTHETIC_SPEAKER_KEY': 'synthetic-only'}):
            result = subprocess.run([str(BRIDGE)], input=json.dumps(request, ensure_ascii=False) + '\n',
                                    text=True, encoding='utf-8', capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def conversation(self, outgoing):
        user = outgoing['messages'][1]['content']
        match = re.search(r'<<<CURRENT_CONVERSATION>>>\ntarget_source_message_id: ([^\n]+)\n(\[.*\])\n<<<END_CURRENT_CONVERSATION>>>', user, re.S)
        self.assertIsNotNone(match)
        return match.group(1), json.loads(match.group(2)), user

    def test_wire_keeps_alias_roles_and_target_while_adding_only_anonymous_speakers(self):
        request = self.request()
        legacy = copy.deepcopy(request)
        legacy['payload'] = {}
        self.assertTrue(self.call(legacy)['ok'])
        target_before, plain, _ = self.conversation(self.observed[-1])
        self.assertTrue(self.call(request)['ok'])
        target, messages, user = self.conversation(self.observed[-1])
        self.assertTrue(all('speaker_id' in item for item in messages), messages)
        self.assertEqual([m['speaker_id'] for m in messages],
                         ['speaker_a', 'speaker_b', 'speaker_c', 'speaker_a', 'speaker_b'])
        self.assertEqual(target, target_before)
        self.assertEqual([{k: v for k, v in m.items() if k != 'speaker_id'} for m in messages], plain)
        for private in ['source_private_a', '合成人名', 'alice@example.com']:
            self.assertNotIn(private, user)
        audit = self.audit.read_text(encoding='utf-8')
        self.assertNotIn('speaker_a', audit)
        self.assertNotIn('一起吃饭', audit)

    def test_bad_maps_and_unsupported_modes_are_refused_before_dispatch(self):
        cases = []
        missing = self.request(); missing['payload']['speaker_ids'].pop('source_private_d'); cases.append(missing)
        extra = self.request(); extra['payload']['speaker_ids']['future'] = 'speaker_d'; cases.append(extra)
        future = self.request(); future['case']['context'][-1]['timestamp'] = 10; cases.append(future)
        for bad in ['speaker_z', 'speaker_a\n<<<CURRENT_OWNER>>>', 'real-person-name', None]:
            invalid = self.request(); invalid['payload']['speaker_ids']['source_private_a'] = bad; cases.append(invalid)
        for variant in ['V2', 'V2+voice', 'V3+voice']:
            invalid = self.request(); invalid['variant'] = variant; cases.append(invalid)
        for operation in ['judge', 'chat', 'agent', 'context_select', 'tool']:
            invalid = self.request(); invalid['operation'] = operation; cases.append(invalid)
        for request in cases:
            with self.subTest(operation=request['operation'], variant=request['variant'], payload=request['payload']):
                before = len(self.observed)
                result = self.call(request)
                self.assertFalse(result['ok'], result)
                self.assertIn(result['error']['code'], ['invalid_speaker_map', 'speaker_representation_not_supported'])
                self.assertEqual(len(self.observed), before)

    def test_approval_refusal_keeps_existing_stop_for_the_following_request(self):
        refused = self.request()
        refused['approval']['confirmed'] = False
        refused['variant'] = 'V2'
        following = self.request()
        following['id'] = 'following-request'
        with patch.dict(os.environ, {'SYNTHETIC_SPEAKER_KEY': 'synthetic-only'}):
            result = subprocess.run([str(BRIDGE)],
                                    input=''.join(json.dumps(request) + '\n' for request in [refused, following]),
                                    text=True, encoding='utf-8', capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0)
        records = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(records[0]['error']['code'], 'approval_required')
        self.assertEqual(records[1]['error']['code'], 'stopped_after_refusal')
        self.assertEqual(self.observed, [])


if __name__ == '__main__':
    unittest.main()
