"""Real build/run entry points and production Rust bridge; synthetic loopback only.

The mock supplies fixed QA/verification/quality oracles, not real model evidence.
All exports, body-bearing sets, ledgers and reports use fresh temporary folders
under the authorized log root. No build or external endpoint is started here.
"""
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
import http.server
import io
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import unittest
from unittest.mock import patch

import eval_common
from test_support import module, synthetic_messages


BRIDGE = Path(__file__).resolve().parents[2] / 'target/debug/examples/soul_eval_bridge.exe'
LOG_ROOT = Path('E:/Project/Soul-longrun-logs') if os.name == 'nt' else Path(tempfile.gettempdir())
SOURCE_BODY = 'PRIVATE_SYNTHETIC_SOURCE_BODY'
QUESTION_BODY = 'PRIVATE_SYNTHETIC_QUESTION_BODY'
CANDIDATE_BODY = 'PRIVATE_SYNTHETIC_CANDIDATE_BODY'
FUTURE_BODY = 'PRIVATE_SYNTHETIC_FUTURE_BODY'


def read_lines(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


class SelfQaPipelineTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(BRIDGE.is_file(), 'main session must build the production Rust bridge before this test')
        self.build, self.runner = module('build_sets'), module('run')
        folder = tempfile.TemporaryDirectory(prefix='m3-1-selfqa-', dir=LOG_ROOT)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.rows = synthetic_messages()
        for index, row in enumerate(self.rows):
            row['text'] = f'合成任务进度 {SOURCE_BODY} 项目{index} 已安排'
        self.rows[-1]['text'] = FUTURE_BODY
        self.original_by_text = {row['text']: row for row in self.rows}
        self.source = self.root / 'synthetic-export.jsonl'
        self.source.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in [
            {'type': 'header', 'format': 'soul-import-v1', 'version': 1}, *self.rows]), encoding='utf-8')
        self.sets, self.output = self.root / 'sets', self.root / 'score'
        self.build_mode, self.score_mode = 'accepted', 'correct'
        self.observed, self.mock_errors = [], []
        self.bridge_inputs = []
        self.accepted_answer = None
        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                try:
                    request = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                    content, status = owner.mock_response(request)
                except Exception as error:
                    owner.mock_errors.append(type(error).__name__ + ': ' + str(error) +
                                             '; synthetic user prefix=' + request['messages'][1]['content'][:300])
                    content, status = 'mock oracle failed', 500
                body = json.dumps({'choices': [{'message': {'content': content}}],
                                   'usage': {'prompt_tokens': 3, 'completion_tokens': 2, 'total_tokens': 5}}).encode('utf-8')
                self.send_response(status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        endpoint_patch = patch.object(eval_common, 'ENDPOINT', f'http://127.0.0.1:{server.server_port}')
        endpoint_patch.start()
        self.addCleanup(endpoint_patch.stop)
        environment_patch = patch.dict(os.environ, {'SYNTHETIC_SELFQA_KEY': 'synthetic-only'})
        environment_patch.start()
        self.addCleanup(environment_patch.stop)
        original_call = eval_common.Bridge.call
        def observe_call(bridge, operation, case, history, *args, **kwargs):
            payload = kwargs.get('payload', {})
            self.bridge_inputs.append((operation, case, history, payload))
            self.assertTrue(all(item['timestamp'] < case['as_of'] for item in history + case['context']))
            self.assertNotIn(FUTURE_BODY, json.dumps([case, history]))
            self.assertTrue(set(case).issubset({'case_id', 'contact_id', 'as_of', 'context', 'query'}))
            for gold_field in ('answer', 'evidence', 'source_ids'):
                self.assertNotIn(gold_field, case)
            if operation == 'chat':
                self.assertFalse(payload)
            if payload.get('task') == 'build_selfqa':
                self.assertTrue(all(self.local_sets['split_time'] <= item['timestamp'] < case['as_of']
                                    for item in payload['data']['sources']))
            return original_call(bridge, operation, case, history, *args, **kwargs)
        call_patch = patch.object(eval_common.Bridge, 'call', observe_call)
        call_patch.start()
        self.addCleanup(call_patch.stop)

    def mock_response(self, request):
        user = request['messages'][1]['content']
        self.assertNotIn(FUTURE_BODY, user)
        self.assertNotIn(self.rows[0]['conversation_id'], user)
        if 'source_message_id: evaluation_payload\n' in user:
            material = user[user.index('{'):]
            # The production text redactor masks 10-digit epoch numbers as
            # unquoted account placeholders. The mock parses those as unknown;
            # exact chronology is asserted on actual Bridge.call inputs above.
            material = re.sub(r'(?<=:)\[账号已占位\](?=[,}])', 'null', material)
            payload, _ = json.JSONDecoder().raw_decode(material)
            task, data = payload['task'], payload['data']
            self.observed.append((task, data, user))
            if self.build_mode == 'http_403':
                return '', 403
            if task in ('build_selfqa', 'verify_qa_answer'):
                _, case, _, original_payload = self.bridge_inputs[-1]
                original_sources = {item['text']: item for item in original_payload['data']['sources']}
                self.assertEqual({item['text'] for item in data['sources']}, set(original_sources))
                for item in data['sources']:
                    original = self.original_by_text[item['text']]
                    self.assertEqual(original_sources[item['text']]['source_id'], original['_source_id'])
                    self.assertEqual(item['source_id'], item['message_id'])
                    self.assertRegex(item['source_id'], r'^src_[a-z]+_ref$')
                    self.assertLess(eval_common.message_timestamp(original), case['as_of'])
                    self.assertGreaterEqual(eval_common.message_timestamp(original), self.local_sets['split_time'])
            if task == 'build_selfqa':
                source = data['sources'][0]
                self.accepted_answer = source['text']
                item = {'question': f'合成任务进度 {QUESTION_BODY}？', 'answer': source['text'],
                        'category': 'progress', 'evidence': [{'source_id': source['source_id'], 'quote': source['text']}]}
                if self.build_mode == 'future_citation':
                    item['evidence'][0]['source_id'] = self.rows[-1]['_source_id']
                elif self.build_mode == 'fake_quote':
                    item['evidence'][0]['quote'] = 'PRIVATE_SYNTHETIC_FAKE_QUOTE'
                return json.dumps(item, ensure_ascii=False), 200
            if task == 'verify_qa_answer':
                return json.dumps({'supported': 'unknown' if self.build_mode == 'invalid_verification' else
                                   self.build_mode != 'unsupported'}), 200
            if task == 'chat_quality':
                self.assertEqual(data['standard_answer'], self.accepted_answer)
                self.assertTrue(data['evidence'])
                verdict = {'answer_correct': 0 if self.score_mode == 'refusal' else 1,
                           'hallucination': 0, 'refusal': int(self.score_mode == 'refusal')}
                return json.dumps({'correct': 'unknown'} if self.score_mode == 'invalid_verdict' else verdict), 200
            if task == 'failure_attribution':
                return json.dumps({'category': 'other'}), 200
            raise AssertionError('unexpected evaluation task: ' + task)
        self.observed.append(('chat', None, user))
        # Neither the QA gold answer nor evidence metadata is a generation field.
        self.assertNotIn('standard_answer', user)
        self.assertNotIn('"source_ids"', user)
        self.assertNotIn('"evidence"', user)
        self.assertIn(QUESTION_BODY, user)
        if self.score_mode == 'unresolvable_citation':
            return f'{CANDIDATE_BODY} [source:src_unknown_ref]', 200
        sources = re.findall(r'source_message_id: ([^\n]+)\nspeaker: [^\n]+\n([^\n]*)', user)
        alias = next(identifier for identifier, text in sources if text == self.accepted_answer)
        if self.score_mode == 'refusal':
            return f'{CANDIDATE_BODY} 资料不足，无法确认。', 200
        return f'{CANDIDATE_BODY} {self.accepted_answer} [source:{alias}]', 200

    def build_sets(self, *, mode='accepted', count=1, local_only=False):
        self.build_mode = mode
        self.local_sets = self.build.build_local_sets(self.rows, qa_limit=count)
        args = ['--input', str(self.source), '--out', str(self.sets), '--qa-limit', str(count),
                '--concurrency', '1', '--bridge-command', json.dumps([str(BRIDGE)]),
                '--key-env', 'SYNTHETIC_SELFQA_KEY', '--approved-egress']
        if local_only:
            args += ['--local-only']
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            self.build_exit = self.build.main(args)
        self.assertFalse(self.mock_errors, self.mock_errors)
        self.summary = json.loads((self.sets / 'sets-summary.json').read_text(encoding='utf-8'))
        self.qa = read_lines(self.sets / 'selfqa.jsonl')
        public = stdout.getvalue() + stderr.getvalue() + (self.sets / 'sets-summary.json').read_text(encoding='utf-8') + (
            self.sets / 'qa-progress.jsonl').read_text(encoding='utf-8')
        for private in (SOURCE_BODY, QUESTION_BODY, CANDIDATE_BODY, FUTURE_BODY, self.rows[0]['conversation_id']):
            self.assertNotIn(private, public)
        self.assertEqual(read_lines(self.sets / 'source-map.jsonl'), eval_common.source_map(self.rows))
        self.assertEqual(self.summary['selfqa'], len(self.qa))
        self.assertEqual(self.summary['qa_available_seeds'], count)
        for case in self.qa:
            seed = next(item for item in self.local_sets['qa_seeds'] if item['case_id'] == case['case_id'])
            self.assertEqual(case['source_ids'], sorted(item['source_id'] for item in case['evidence']))
            self.assertTrue(set(case['source_ids']).issubset(item['source_id'] for item in seed['sources']))
            self.assertEqual(case['answer'], self.accepted_answer)
            self.assertTrue(all(item['timestamp'] < case['as_of'] for item in eval_common.safe_history(self.rows, case)))
        return self.summary

    def score(self, mode='correct'):
        self.score_mode = mode
        args = ['--track', 'chat', '--sets', str(self.sets), '--history', str(self.source),
                '--out', str(self.output), '--variants', 'V2', '--concurrency', '1',
                '--bridge-command', json.dumps([str(BRIDGE)]), '--key-env', 'SYNTHETIC_SELFQA_KEY', '--approved-egress']
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            self.score_exit = self.runner.main(args)
        self.assertFalse(self.mock_errors, self.mock_errors)
        report_path = self.output / 'chat-V2.report.json'
        report = json.loads(report_path.read_text(encoding='utf-8'))
        self.records = read_lines(self.output / 'chat-V2.private.jsonl')
        public = report_path.read_text(encoding='utf-8') + stdout.getvalue() + stderr.getvalue()
        for private in (SOURCE_BODY, QUESTION_BODY, CANDIDATE_BODY, FUTURE_BODY, self.rows[0]['conversation_id']):
            self.assertNotIn(private, public)
        counts = dict(Counter(item[0] for item in self.observed))
        print(json.dumps({'synthetic_selfqa': self.build_mode, 'score_oracle': mode, 'build_exit': self.build_exit,
                          'qa_status': self.summary['qa_status'], 'available': self.summary['qa_available_seeds'],
                          'accepted': self.summary['selfqa'], 'rejected': self.summary['qa_rejection_counts'],
                          'score_exit': self.score_exit, 'cases': report['cases'], 'completed': report['completed'],
                          'missing': report['missing'], 'http_calls': counts,
                          'answer_correct': report['metrics']['answer_correct'],
                          'citation_hit': report['metrics']['citation_hit']}, ensure_ascii=True))
        return report

    def assert_empty_score(self):
        before = len(self.observed)
        report = self.score()
        self.assertEqual(self.score_exit, 1)
        self.assertEqual(len(self.observed), before)
        self.assertEqual((report['cases'], report['completed'], report['missing']), (0, 0, 0))
        self.assertEqual(self.records, [])
        for metric in report['metrics'].values():
            self.assertEqual((metric['n'], metric['mean'], metric['ci95']), (0, None, None))

    def test_qa_files_from_real_build_are_scored_by_real_chat_runner(self):
        summary = self.build_sets(count=3)
        self.assertEqual(self.build_exit, 0)
        self.assertEqual(summary['qa_rejection_counts'], {'accepted': 3})
        self.assertEqual(len(read_lines(self.sets / 'qa-progress.jsonl')), 3)
        report = self.score()
        self.assertEqual(self.score_exit, 0)
        self.assertEqual((report['cases'], report['completed'], report['missing']), (3, 3, 0))
        self.assertEqual(Counter(item[0] for item in self.observed),
                         {'build_selfqa': 3, 'verify_qa_answer': 3, 'chat': 3, 'chat_quality': 3})
        for name, expected in (('answer_correct', 1), ('citation_hit', 1), ('hallucination', 0), ('refusal', 0), ('tokens', 5)):
            self.assertEqual((report['metrics'][name]['n'], report['metrics'][name]['mean']), (3, expected))
        self.assertTrue(all(record['status'] == 'ok' for record in self.records))
        for path in (self.sets / 'dispatch.jsonl', self.output / 'dispatch.jsonl'):
            ledger = read_lines(path)
            self.assertEqual(Counter(row['event'] for row in ledger), {'dispatch': 6, 'result': 6})
            self.assertNotIn(SOURCE_BODY, path.read_text(encoding='utf-8'))

    def test_future_citation_is_rejected_before_answer_verification(self):
        self.build_sets(mode='future_citation')
        self.assertEqual(self.build_exit, 1)
        self.assertEqual(self.summary['qa_rejection_counts'], {'unknown_or_future_citation': 1})
        self.assertEqual([item[0] for item in self.observed], ['build_selfqa'])
        self.assert_empty_score()

    def test_fake_quote_is_rejected_before_answer_verification(self):
        self.build_sets(mode='fake_quote')
        self.assertEqual(self.build_exit, 1)
        self.assertEqual(self.summary['qa_rejection_counts'], {'quote_not_in_source': 1})
        self.assertEqual([item[0] for item in self.observed], ['build_selfqa'])
        self.assert_empty_score()

    def test_unsupported_answer_is_rejected_after_valid_citation(self):
        self.build_sets(mode='unsupported')
        self.assertEqual(self.build_exit, 1)
        self.assertEqual(self.summary['qa_rejection_counts'], {'unsupported_answer': 1})
        self.assertEqual([item[0] for item in self.observed], ['build_selfqa', 'verify_qa_answer'])
        self.assert_empty_score()

    def test_unknown_answer_verification_is_missing(self):
        self.build_sets(mode='invalid_verification')
        self.assertEqual(self.build_exit, 1)
        self.assertEqual(self.summary['qa_rejection_counts'], {'invalid_verification_output': 1})
        self.assert_empty_score()

    def test_local_only_build_has_no_qa_and_no_scoring_credit(self):
        summary = self.build_sets(local_only=True)
        self.assertEqual(self.build_exit, 0)
        self.assertEqual(summary['qa_status'], 'not_run_local_only')
        self.assertEqual(summary['qa_rejected'], 0)
        self.assertEqual(read_lines(self.sets / 'qa-progress.jsonl'), [])
        self.assert_empty_score()
        self.assertEqual(self.observed, [])

    def test_http_403_stops_qa_build_and_empty_score_remains_missing(self):
        summary = self.build_sets(mode='http_403', count=3)
        self.assertEqual(self.build_exit, 2)
        self.assertEqual(summary['qa_status'], 'stopped_after_refusal')
        self.assertEqual(summary['stop_reason'], 'HTTP_403')
        self.assertEqual(summary['qa_rejected'], 3)
        self.assertEqual(len(self.observed), 1)
        self.assertGreater(summary['replay'], 0)
        self.assert_empty_score()

    def test_unresolvable_chat_citation_does_not_reach_quality_or_success(self):
        self.build_sets()
        report = self.score('unresolvable_citation')
        self.assertEqual(self.score_exit, 1)
        self.assertEqual((report['completed'], report['missing']), (0, 1))
        self.assertEqual(self.records[0]['status'], 'BRIDGE_UNRESOLVABLE_CITATION')
        self.assertEqual(report['metrics']['citation_hit']['n'], 0)
        self.assertIsNone(report['metrics']['answer_correct']['mean'])
        self.assertNotIn('chat_quality', [item[0] for item in self.observed])

    def test_unknown_chat_quality_is_missing_not_success(self):
        self.build_sets()
        report = self.score('invalid_verdict')
        self.assertEqual(self.score_exit, 1)
        self.assertEqual((report['completed'], report['missing']), (0, 1))
        self.assertEqual(self.records[0]['status'], 'INVALID_CHAT_QUALITY_VERDICT')
        self.assertEqual(report['metrics']['answer_correct']['n'], 0)
        self.assertIsNone(report['metrics']['answer_correct']['mean'])

    def test_refusal_can_be_scored_but_does_not_receive_answer_credit(self):
        self.build_sets()
        report = self.score('refusal')
        self.assertEqual(self.score_exit, 0)  # A completed measurement is not a correct answer.
        self.assertEqual((report['completed'], report['missing']), (1, 0))
        for name, value in (('answer_correct', 0), ('citation_hit', 0), ('hallucination', 0), ('refusal', 1)):
            self.assertEqual((report['metrics'][name]['n'], report['metrics'][name]['mean']), (1, value))
        self.assertEqual(self.records[0]['attribution'], 'other')
        self.assertEqual(Counter(item[0] for item in self.observed),
                         {'build_selfqa': 1, 'verify_qa_answer': 1, 'chat': 1, 'chat_quality': 1, 'failure_attribution': 1})


if __name__ == '__main__':
    unittest.main()
