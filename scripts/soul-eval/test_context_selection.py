"""Synthetic JSONL tests for local-only Rust context selection."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest


BRIDGE = Path(__file__).resolve().parents[2] / 'target/debug/examples/soul_eval_bridge.exe'


def message(mid, timestamp, text='meeting', contact='contact-a'):
    return {'message_id': mid, 'contact_id': contact, 'timestamp': timestamp,
            'is_owner': False, 'text': text}


class ContextSelectionTests(unittest.TestCase):
    def call(self, context, history, as_of=100, extra=None):
        with tempfile.TemporaryDirectory(prefix='soul-context-synthetic-') as folder:
            audit = Path(folder) / 'must-not-exist.jsonl'
            request = {'id': 'synthetic-context', 'operation': 'context_select',
                       'audit_path': str(audit), 'api_key_env': 'MUST_NOT_READ',
                       'case': {'case_id': 'synthetic-case', 'contact_id': 'contact-a',
                                'as_of': as_of, 'context': context, 'query': 'hiddenreference'},
                       'history': history, 'payload': {'condition': 'C12+R',
                                                       'reference': 'hiddenreference'}}
            if extra:
                request.update(extra)
            completed = subprocess.run([str(BRIDGE)], input=json.dumps(request) + '\n',
                                       text=True, encoding='utf-8', capture_output=True, timeout=15)
            self.assertEqual(completed.returncode, 0)
            self.assertEqual(completed.stderr, '')
            self.assertFalse(audit.exists(), 'local selection must never dispatch or open audit')
            return json.loads(completed.stdout)

    def test_selection_is_local_time_safe_and_keeps_original_c12_messages(self):
        context = [message(f'm_c{i:02}', 50 + i) for i in range(24)]
        history = [message('m_old', 1), message('m_boundary', 50),
                   message('m_target', 100), message('m_future', 101),
                   message('m_other', 1, contact='contact-b'), context[0]]
        response = self.call(context, history)
        self.assertTrue(response.get('ok'), response)
        self.assertFalse(response['executed'])
        result = response['result']
        self.assertEqual(result['until'], 99)
        self.assertEqual(result['retrieved_ids'], ['m_old'])
        self.assertEqual(result['context'], [history[0]] + context)
        self.assertEqual(result['query_scope'], 'C12 messages only')

    def test_top5_ties_and_duplicate_source_ids_are_deterministic(self):
        context = [message('m_context', 50)]
        history = [message(f'm_{i:02}', 1) for i in range(7, 0, -1)]
        history.append(history[-1].copy())
        response = self.call(context, history)
        self.assertTrue(response.get('ok'), response)
        self.assertEqual(response['result']['retrieved_ids'],
                         ['m_01', 'm_02', 'm_03', 'm_04', 'm_05'])

    def test_future_or_other_contact_documents_cannot_change_idf_or_query(self):
        context = [message('m_context', 50, 'apples oranges')]
        safe = [message('m_a', 1, 'apples'), message('m_b', 2, 'oranges'),
                message('m_hidden', 3, 'hiddenreference')]
        baseline = self.call(context, safe)
        polluted = self.call(context + [message('m_future_context', 100, 'hiddenreference')],
                             safe + [message(f'm_future_{i}', 100, 'apples') for i in range(10)]
                             + [message('m_contact', 1, 'apples', 'contact-b')])
        self.assertTrue(baseline.get('ok'), baseline)
        self.assertEqual(baseline['result'], polluted['result'])
        self.assertNotIn('m_hidden', baseline['result']['retrieved_ids'])

    def test_invalid_condition_and_underflow_are_refused_locally(self):
        response = self.call([], [], extra={'payload': {'condition': 'unknown'}})
        self.assertEqual(response['error']['code'], 'invalid_context_condition')
        response = self.call([], [], as_of=-(2 ** 63))
        self.assertEqual(response['error']['code'], 'invalid_as_of')


if __name__ == '__main__':
    unittest.main()
