import json
from pathlib import Path
from types import SimpleNamespace
import unittest
import probe_status


class ProbeStatusTests(unittest.TestCase):
    def test_generator_then_judge_auth_failure_without_any_subsequent_request(self):
        requests = []

        def invoke(command, **kwargs):
            request = json.loads(kwargs['input'])
            requests.append(request)
            response = {'ok': True, 'http_status': 200, 'text': 'BODY_MUST_NOT_BE_RECORDED'}
            if request['operation'] == 'judge':
                response = {'ok': False, 'error': {'code': 'http_status', 'http_status': 401}}
            return SimpleNamespace(stdout=json.dumps(response))

        result = probe_status.probe(['synthetic-bridge'], 'SYNTHETIC_KEY', Path('synthetic-only'), invoke)
        self.assertEqual([r['model'] for r in requests], ['gpt-6.1-sol', 'gpt-5.6-sol'])
        self.assertEqual([r['http_status'] for r in result], [200, 401])
        self.assertNotIn('BODY_MUST_NOT_BE_RECORDED', json.dumps(result))
        self.assertEqual({r['api_key_env'] for r in requests}, {'SYNTHETIC_KEY'})

    def test_local_approval_refusal_stops_without_a_second_call(self):
        calls = []

        def invoke(command, **kwargs):
            calls.append(command)
            return SimpleNamespace(stdout='{"ok":false,"error":{"code":"approval_required","http_status":null}}')

        result = probe_status.probe(['synthetic-bridge'], 'SYNTHETIC_KEY', Path('synthetic-only'), invoke)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result[0]['code'], 'approval_required')

    def test_generator_401_stops_without_trying_judge(self):
        calls = []

        def invoke(command, **kwargs):
            calls.append(command)
            return SimpleNamespace(stdout='{"ok":false,"error":{"code":"http_status","http_status":401}}')

        result = probe_status.probe(['synthetic-bridge'], 'SYNTHETIC_KEY', Path('synthetic-only'), invoke)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result[0]['http_status'], 401)


if __name__ == '__main__':
    unittest.main()
