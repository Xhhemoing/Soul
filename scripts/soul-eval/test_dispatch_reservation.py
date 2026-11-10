"""Every request that leaves holds tokens first. Synthetic material, the real bridge and loopback only."""
import contextlib
import http.server
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent))
import eval_common as common
import mcp_server
from test_support import FAKE_BRIDGE, FakeBridgeProcesses, synthetic_messages

BRIDGE = Path(__file__).resolve().parents[2] / 'target/debug/examples/soul_eval_bridge.exe'
KEY = 'SYNTHETIC_RESERVATION_KEY'
MARGIN = 65536
JUDGE = dict(payload={'task': 'verify_qa_answer', 'data': {'text': '合成材料'}, 'rubric': '仅合成'}, model='gpt-6-sol')


class Endpoint:
    """A loopback listener that records what it was sent and can hold an answer back."""

    def __init__(self, test, usage={'total_tokens': 5}, disconnect=False):
        self.bodies, self.usage, self.disconnect = [], usage, disconnect
        self.arrived, self.go = threading.Event(), threading.Event()
        self.go.set()
        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                owner.bodies.append(self.rfile.read(int(self.headers['Content-Length'])))
                owner.arrived.set()
                if not owner.go.wait(20) or owner.disconnect:
                    self.close_connection = True
                    return
                body = json.dumps({'choices': [{'message': {'content': '{"supported":true}'}}],
                                   **({'usage': owner.usage} if owner.usage is not None else {})}).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        test.addCleanup(server.server_close)
        test.addCleanup(server.shutdown)
        test.addCleanup(self.go.set)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{server.server_port}'


class Wire(unittest.TestCase):
    def setUp(self):
        self.assertTrue(BRIDGE.is_file(), 'main session must build the production bridge before this test')
        folder = tempfile.TemporaryDirectory(prefix='soul-reservation-synthetic-')
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.ledger = self.root / 'dispatch.jsonl'
        environment = patch.dict(os.environ, {KEY: 'synthetic-only'})
        environment.start()
        self.addCleanup(environment.stop)

    def listen(self, **kwargs):
        endpoint = Endpoint(self, **kwargs)
        patched = patch.object(common, 'ENDPOINT', endpoint.url)
        patched.start()
        self.addCleanup(patched.stop)
        return endpoint

    def policy(self, limit=3000000):
        return common.DispatchPolicy([self.ledger], token_limit=limit)

    def bridge(self, policy):
        return common.Bridge([str(BRIDGE)], KEY, approved=True, audit_path=self.ledger, dispatch_policy=policy)

    def case(self, name='synthetic-1'):
        return {'case_id': name, 'as_of': 10, 'context': []}

    def lines(self, event=None):
        rows = [json.loads(line) for line in self.ledger.read_text(encoding='utf-8').splitlines()] if self.ledger.exists() else []
        return [row for row in rows if event is None or row['event'] == event]

    def occupied(self, policy):
        stats = policy.snapshot()
        return stats['known_tokens'], stats['reserved_tokens']


class BridgeWireTests(Wire):
    def test_a_request_is_sent_with_the_limit_and_holds_every_byte_until_its_usage_is_known(self):
        endpoint, policy = self.listen(), self.policy()
        self.assertTrue(self.bridge(policy).call('judge', self.case(), [], **JUDGE)['ok'])
        self.assertEqual(len(endpoint.bodies), 1)
        self.assertEqual(json.loads(endpoint.bodies[0])['max_completion_tokens'], common.COMPLETION_LIMIT)
        [line] = self.lines('dispatch')
        self.assertEqual(line['reserved_tokens'], len(endpoint.bodies[0]) + common.COMPLETION_LIMIT + MARGIN)
        self.assertRegex(line['reservation_id'], '^[0-9a-f]{32}$')
        # Known usage has taken the place of the hold, and nothing is left pending in this process.
        self.assertEqual(self.occupied(policy), (5, 0))

    def test_a_request_that_does_not_fit_is_not_sent_and_stops_the_run(self):
        endpoint, policy = self.listen(), self.policy(limit=MARGIN)
        bridge = self.bridge(policy)
        with self.assertRaisesRegex(common.StopEgress, '^TOKEN_LIMIT$'):
            bridge.call('judge', self.case(), [], **JUDGE)
        with self.assertRaisesRegex(common.StopEgress, '^EGRESS_STOPPED$'):
            bridge.call('judge', self.case('synthetic-2'), [], **JUDGE)
        self.assertEqual((endpoint.bodies, self.lines()), ([], []))
        self.assertEqual((bridge.stop_reason, bridge.stopped.is_set(), self.occupied(policy)), ('TOKEN_LIMIT', True, (0, 0)))

    def test_requests_whose_usage_never_came_back_keep_their_hold_until_the_next_does_not_fit(self):
        endpoint = self.listen(usage=None)
        first = self.bridge(self.policy())
        first.call('judge', self.case(), [], **JUDGE)
        hold = self.lines('dispatch')[0]['reserved_tokens']
        # Room for two such requests and not for a third. Before reservations an unknown usage counted as nothing.
        policy = self.policy(limit=3 * hold - 1)
        bridge = self.bridge(policy)
        bridge.call('judge', self.case('synthetic-2'), [], **JUDGE)
        self.assertEqual(self.occupied(policy), (0, 2 * hold))
        with self.assertRaisesRegex(common.StopEgress, '^TOKEN_LIMIT$'):
            bridge.call('judge', self.case('synthetic-3'), [], **JUDGE)
        self.assertEqual((len(endpoint.bodies), len(self.lines('dispatch'))), (2, 2))

    def test_a_transport_failure_keeps_its_hold(self):
        endpoint, policy = self.listen(disconnect=True), self.policy()
        with self.assertRaisesRegex(common.EvalError, '^BRIDGE_TRANSPORT_FAILED$'):
            self.bridge(policy).call('judge', self.case(), [], **JUDGE)
        [line] = self.lines('dispatch')
        self.assertEqual(self.occupied(policy), (0, line['reserved_tokens']))
        self.assertEqual(line['reserved_tokens'], len(endpoint.bodies[0]) + common.COMPLETION_LIMIT + MARGIN)

    def test_a_request_in_flight_holds_its_tokens_against_the_next_one(self):
        endpoint = self.listen()
        self.bridge(self.policy()).call('judge', self.case('synthetic-0'), [], **JUDGE)
        hold = self.lines('dispatch')[0]['reserved_tokens']
        endpoint.arrived.clear()
        endpoint.go.clear()
        # Room for one more request, not two: 5 known tokens, then one hold.
        policy = self.policy(limit=5 + 2 * hold - 1)
        bridge, answers = self.bridge(policy), []
        thread = threading.Thread(target=lambda: answers.append(bridge.call('judge', self.case('synthetic-1'), [], **JUDGE)))
        thread.start()
        try:
            self.assertTrue(endpoint.arrived.wait(20))
            self.assertEqual(self.occupied(policy), (5, hold))
            with self.assertRaisesRegex(common.StopEgress, '^TOKEN_LIMIT$'):
                bridge.call('judge', self.case('synthetic-2'), [], **JUDGE)
        finally:
            endpoint.go.set()
            thread.join(20)
        self.assertEqual((len(answers), len(endpoint.bodies)), (1, 2))
        self.assertEqual(bridge.stop_reason, 'TOKEN_LIMIT')

    def test_without_a_policy_nothing_leaves_and_local_requests_still_work(self):
        endpoint = self.listen()
        bridge = common.Bridge([str(BRIDGE)], KEY, approved=True, audit_path=self.ledger)
        history = [{'message_id': 'm_1', 'contact_id': 'c_a', 'timestamp': 1, 'is_owner': False, 'text': '合成约定周五碰面'}]
        local = bridge.call('tool', self.case() | {'contact_id': 'c_a', 'query': '周五'}, history, tool='search_history')
        self.assertTrue(local['ok'])
        for operation, extra in (('judge', JUDGE), ('draft', {}), ('chat', {}), ('agent', {}), ('tool', {'tool': 'draft_reply'})):
            with self.subTest(operation=operation), self.assertRaisesRegex(common.EvalError, '^DISPATCH_POLICY_REQUIRED$'):
                bridge.call(operation, self.case(), [], **extra)
        self.assertEqual((endpoint.bodies, self.lines(), bridge.fatal_code), ([], [], 'DISPATCH_POLICY_REQUIRED'))

    def test_the_bridge_agrees_which_requests_leave(self):
        # Prepare is refused for exactly the requests this harness sends without a reservation.
        self.listen()
        frame = {'id': 'synthetic', 'model': 'gpt-6.1-sol', 'endpoint': common.ENDPOINT, 'variant': 'V2',
                 'case': self.case() | {'contact_id': 'c_a', 'query': '周五'}, 'history': [], 'approval': {'confirmed': True},
                 'prepare': True, 'completion_limit': common.COMPLETION_LIMIT}
        for operation, tool in (('context_select', None), ('tool', 'search_history'), ('tool', 'get_person'), ('tool', 'propose_action'),
                                ('tool', 'no_such_tool'), ('tool', 'draft_reply'), ('draft', None), ('chat', None), ('agent', None),
                                ('judge', None), ('no_such_operation', None)):
            with self.subTest(operation=operation, tool=tool):
                request = frame | {'operation': operation} | ({'tool': tool} if tool else {}) | (
                    {'payload': JUDGE['payload']} if operation == 'judge' else {})
                answer = json.loads(subprocess.run([str(BRIDGE)], input=json.dumps(request, ensure_ascii=False) + '\n',
                                                   capture_output=True, text=True, encoding='utf-8', timeout=15).stdout)
                refused = (answer.get('error') or {}).get('code') == 'invalid_prepare_request'
                self.assertEqual(refused, not common.leaves_machine(operation, tool), answer)


class McpWireTests(Wire):
    HISTORY = [{'message_id': 'm_1', 'contact_id': 'c_a', 'timestamp': 1, 'is_owner': False, 'text': '合成问题周五有空吗'}]
    DRAFT = {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
             'params': {'name': 'draft_reply', 'arguments': {'target_message_id': 'm_1'}}}

    def server(self, policy):
        bridge = mcp_server.StdioBridge([str(BRIDGE)], KEY, True, {'names': [], 'accounts': []}, self.ledger, policy)
        return mcp_server.SnapshotServer(bridge, self.HISTORY, 10, True), bridge

    def test_a_draft_holds_tokens_and_is_sent_with_the_limit(self):
        endpoint = self.listen()
        patched = patch.object(mcp_server, 'ENDPOINT', endpoint.url)
        patched.start()
        self.addCleanup(patched.stop)
        policy = self.policy()
        server, _ = self.server(policy)
        result = server.handle(self.DRAFT)['result']
        self.assertFalse(result['isError'], result)
        self.assertEqual(json.loads(endpoint.bodies[0])['max_completion_tokens'], common.COMPLETION_LIMIT)
        [line] = self.lines('dispatch')
        self.assertEqual(line['reserved_tokens'], len(endpoint.bodies[0]) + common.COMPLETION_LIMIT + MARGIN)
        self.assertEqual(self.occupied(policy), (5, 0))

    def test_a_draft_that_does_not_fit_or_has_no_policy_is_not_sent(self):
        endpoint = self.listen()
        patched = patch.object(mcp_server, 'ENDPOINT', endpoint.url)
        patched.start()
        self.addCleanup(patched.stop)
        server, bridge = self.server(self.policy(limit=MARGIN))
        first = server.handle(self.DRAFT)['result']
        second = server.handle(dict(self.DRAFT, id=2))['result']
        self.assertEqual((first['content'][0]['text'], first['stop_reason']), ('TOKEN_LIMIT', 'TOKEN_LIMIT'))
        self.assertEqual((second['content'][0]['text'], second['stop_reason']), ('EGRESS_STOPPED', 'TOKEN_LIMIT'))
        server, bridge = self.server(None)
        result = server.handle(self.DRAFT)['result']
        self.assertEqual((result['content'][0]['text'], result['fatal_code']), ('DISPATCH_POLICY_REQUIRED', 'DISPATCH_POLICY_REQUIRED'))
        # A local tool needs neither a policy nor a hold.
        search = dict(self.DRAFT, params={'name': 'search_history', 'arguments': {'query': '周五', 'contact_id': 'c_a'}})
        fresh, _ = self.server(None)
        self.assertFalse(fresh.handle(search)['result']['isError'])
        self.assertEqual((endpoint.bodies, self.lines()), ([], []))


class McpMainTests(Wire):
    """The command itself: what it gives the adapter, and what it refuses before it serves."""

    def setUp(self):
        super().setUp()
        self.source = self.root / 'synthetic.jsonl'
        self.source.write_text('\n'.join(json.dumps(row, ensure_ascii=False) for row in
            [{'type': 'header', 'format': 'soul-import-v1', 'version': 1}] + synthetic_messages()) + '\n', encoding='utf-8')
        rows = [common.bridge_message(row) for row in common.read_export(self.source)]
        self.target = next(row for row in rows if not row['is_owner'])
        self.ledger = self.root / 'audit' / 'dispatch.jsonl'

    def serve(self, *arguments, drafts=1):
        """Run the command in this process against the loopback endpoint; its answers to that many drafts."""
        endpoint = self.listen()
        wire = ''.join(json.dumps({'jsonrpc': '2.0', 'id': index, 'method': 'tools/call', 'params': {
            'name': 'draft_reply', 'arguments': {'target_message_id': self.target['message_id']}}}) + '\n' for index in range(drafts))
        streams = {name: io.TextIOWrapper(io.BytesIO(wire.encode('utf-8') if name == 'stdin' else b''), encoding='utf-8')
                   for name in ('stdin', 'stdout', 'stderr')}
        argv = ['mcp_server.py', '--snapshot', str(self.source), '--cutoff', str(self.target['timestamp'] + 1),
                '--bridge-command', json.dumps([str(BRIDGE)]), '--key-env', KEY, '--approved-egress', *arguments]
        with patch.object(sys, 'argv', argv), patch.multiple(sys, **streams), patch.object(mcp_server, 'ENDPOINT', endpoint.url):
            mcp_server.main()
        streams['stdout'].flush()
        return endpoint, [json.loads(line)['result'] for line in streams['stdout'].buffer.getvalue().decode('utf-8').splitlines()]

    def test_the_command_holds_tokens_for_a_draft_on_its_audit_file(self):
        endpoint, [answer] = self.serve('--audit-path', str(self.ledger))
        self.assertFalse(answer['isError'], answer)
        [line] = self.lines('dispatch')
        self.assertEqual(line['reserved_tokens'], len(endpoint.bodies[0]) + common.COMPLETION_LIMIT + MARGIN)
        self.assertTrue((self.ledger.parent / '.soul-eval.run.lock').is_file())

    def test_the_command_applies_its_token_limit(self):
        endpoint, answers = self.serve('--audit-path', str(self.ledger), '--token-limit', str(MARGIN), drafts=2)
        self.assertEqual([(answer['content'][0]['text'], answer['stop_reason']) for answer in answers],
                         [('TOKEN_LIMIT', 'TOKEN_LIMIT'), ('EGRESS_STOPPED', 'TOKEN_LIMIT')])
        self.assertEqual((endpoint.bodies, self.lines()), ([], []))

    def test_without_an_audit_file_the_command_sends_no_draft(self):
        endpoint, [answer] = self.serve()
        self.assertEqual((answer['content'][0]['text'], answer['fatal_code']), ('DISPATCH_POLICY_REQUIRED', 'DISPATCH_POLICY_REQUIRED'))
        self.assertEqual(endpoint.bodies, [])

    def test_the_command_refuses_a_limit_no_run_may_have(self):
        for value in ('3000001', '0', '-1'):
            for audit in (['--audit-path', str(self.ledger)], []):
                with self.subTest(value=value, audit=bool(audit)), self.assertRaisesRegex(common.EvalError, '^INVALID_DISPATCH_POLICY$'):
                    self.serve(*audit, '--token-limit', value)

    def test_the_command_refuses_an_audit_folder_inside_the_repository(self):
        inside = common.REPO / 'synthetic-never-created' / 'dispatch.jsonl'
        with self.assertRaisesRegex(common.EvalError, '^PRIVATE_OUTPUT_MUST_BE_OUTSIDE_REPOSITORY$'):
            self.serve('--audit-path', str(inside))
        self.assertFalse(inside.parent.exists())

    def test_a_second_process_cannot_share_the_audit_folder(self):
        from run_lock import RunLock
        # No tool call is given, so neither process could send anything.
        command = [sys.executable, '-B', str(Path(__file__).parent / 'mcp_server.py'), '--snapshot', str(self.source), '--cutoff', '1',
                   '--bridge-command', json.dumps([str(BRIDGE)]), '--audit-path', str(self.ledger)]
        with RunLock(self.ledger.parent):
            locked = subprocess.run(command, input='', capture_output=True, text=True, encoding='utf-8', timeout=30)
        alone = subprocess.run(command, input='', capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual((locked.returncode, locked.stderr.strip()), (1, 'MCP_SETUP_FAILED'))
        self.assertEqual((alone.returncode, alone.stderr.strip()), (0, ''))


class BuildSetsWireTests(Wire):
    def run_build(self, endpoint, *extra):
        import build_sets
        source = self.root / 'synthetic.jsonl'
        if not source.exists():
            source.write_text('\n'.join(json.dumps(row, ensure_ascii=False) for row in
                [{'type': 'header', 'format': 'soul-import-v1', 'version': 1}] + synthetic_messages()) + '\n', encoding='utf-8')
        out = self.root / ('out-' + str(len(list(self.root.glob('out-*')))))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as stderr:
            code = build_sets.main(['--input', str(source), '--out', str(out), '--bridge-command', json.dumps([str(BRIDGE)]),
                                    '--key-env', KEY, '--approved-egress', '--concurrency', '1', '--qa-limit', '2', *extra])
        self.ledger = out / 'dispatch.jsonl'
        return code, out, stderr.getvalue()

    def test_question_building_holds_tokens_for_every_judge_request(self):
        endpoint = self.listen()
        self.run_build(endpoint)
        dispatched = self.lines('dispatch')
        self.assertEqual(len(dispatched), len(endpoint.bodies))
        self.assertGreater(len(dispatched), 0)
        for line, body in zip(dispatched, endpoint.bodies):
            self.assertEqual(json.loads(body)['max_completion_tokens'], common.COMPLETION_LIMIT)
            self.assertEqual(line['reserved_tokens'], len(body) + common.COMPLETION_LIMIT + MARGIN)

    def test_the_first_transport_failure_still_ends_question_building(self):
        # As it did before it had a policy. With one, the bridge would otherwise go on until three failed in a row.
        endpoint = self.listen(disconnect=True)
        code, out, _ = self.run_build(endpoint, '--qa-limit', '4')
        summary = json.loads((out / 'sets-summary.json').read_text(encoding='utf-8'))
        self.assertEqual((code, len(endpoint.bodies), summary['bridge_fatal_code'], summary['stop_reason']),
                         (1, 1, 'BRIDGE_TRANSPORT_FAILED', None))

    def test_a_limit_too_small_for_one_request_sends_nothing_and_reports_the_stop(self):
        endpoint = self.listen()
        code, out, _ = self.run_build(endpoint, '--token-limit', str(MARGIN))
        summary = json.loads((out / 'sets-summary.json').read_text(encoding='utf-8'))
        self.assertEqual((code, summary['stop_reason'], endpoint.bodies, self.lines()), (2, 'TOKEN_LIMIT', [], []))

    def test_a_limit_above_the_run_limit_is_refused_before_anything_is_built(self):
        endpoint = self.listen()
        for value in ('3000001', '0', '-1'):
            with self.subTest(value=value):
                code, out, stderr = self.run_build(endpoint, '--token-limit', value)
                self.assertEqual((code, endpoint.bodies), (1, []))
                self.assertIn('INVALID_DISPATCH_POLICY', stderr)
                self.assertFalse((out / 'replay.jsonl').exists())

    def test_a_second_process_cannot_share_the_output_directory(self):
        import build_sets
        from run_lock import RunLock
        endpoint = self.listen()
        out = self.root / 'locked'
        source = self.root / 'synthetic.jsonl'
        source.write_text('\n'.join(json.dumps(row, ensure_ascii=False) for row in
            [{'type': 'header', 'format': 'soul-import-v1', 'version': 1}] + synthetic_messages()) + '\n', encoding='utf-8')
        launch = ("import sys; sys.path.insert(0, sys.argv[1]); import build_sets; "
                  "raise SystemExit(build_sets.main(['--input', sys.argv[2], '--out', sys.argv[3], '--local-only']))")
        with RunLock(out):
            result = subprocess.run([sys.executable, '-B', '-c', launch, str(Path(__file__).parent), str(source), str(out)],
                                    capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('RUN_ALREADY_ACTIVE', result.stderr)
        self.assertFalse((out / 'replay.jsonl').exists())
        self.assertEqual(endpoint.bodies, [])


class FakeProcessTests(unittest.TestCase):
    """The parts of the exchange a real bridge cannot be made to get wrong."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='soul-reservation-synthetic-')
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.policy = common.DispatchPolicy([self.root / 'dispatch.jsonl'], token_limit=1000)
        environment = patch.dict(os.environ, {KEY: 'synthetic-only'})
        environment.start()
        self.addCleanup(environment.stop)

    def bridge(self, **kwargs):
        return common.Bridge(['synthetic-bridge'], KEY, approved=True, dispatch_policy=self.policy, **kwargs)

    def held(self):
        return self.policy.snapshot()['reserved_tokens']

    def answering(self, answer, tokens=100, **kwargs):
        class Process:
            returncode = 0

            def communicate(self, request, timeout):
                frame = json.loads(request)
                return json.dumps(answer(frame) if callable(answer) else {'id': frame['id']} | answer), ''

        fake = FakeBridgeProcesses(Process, tokens=tokens, **kwargs)
        patched = patch.object(common.subprocess, 'Popen', fake)
        patched.start()
        self.addCleanup(patched.stop)
        return fake

    def test_prepare_gets_no_key_no_audit_file_and_no_key_name(self):
        fake = self.answering({'ok': True, 'text': 'synthetic'})
        bridge = common.Bridge(['synthetic-bridge'], KEY, approved=True, dispatch_policy=self.policy,
                               audit_path=self.root / 'dispatch.jsonl')
        bridge.call('draft', {'case_id': 'synthetic'}, [])
        (prepare, prepare_environment), (dispatch, dispatch_environment) = fake.requests
        self.assertEqual((prepare['prepare'], prepare['completion_limit']), (True, common.COMPLETION_LIMIT))
        self.assertTrue({'audit_path', 'api_key_env', 'reservation'}.isdisjoint(prepare))
        self.assertNotIn(KEY, prepare_environment)
        self.assertIn('PATH', prepare_environment)
        # The request that leaves is the one that was prepared, plus what it holds; its process inherits the key.
        self.assertIsNone(dispatch_environment)
        self.assertEqual(dispatch['reservation']['tokens'], 100)
        self.assertEqual({key: value for key, value in dispatch.items() if key not in ('audit_path', 'api_key_env', 'reservation')},
                         {key: value for key, value in prepare.items() if key != 'prepare'})
        self.assertEqual((dispatch['audit_path'], dispatch['api_key_env']), (str(self.root / 'dispatch.jsonl'), KEY))

    def test_prepare_gets_no_key_whatever_the_case_of_its_name(self):
        # Windows keeps environment names in upper case, so the name given need not match one exactly.
        name = 'Synthetic_Reservation_Mixed_Key'
        with patch.dict(os.environ, {name: 'synthetic-only'}):
            fake = self.answering({'ok': True, 'text': 'synthetic'})
            bridge = common.Bridge(['synthetic-bridge'], name, approved=True, dispatch_policy=self.policy)
            bridge.call('draft', {'case_id': 'synthetic'}, [])
        (_, prepare_names), (_, dispatch_names) = fake.requests
        self.assertEqual(([found for found in prepare_names if found.upper() == name.upper()], dispatch_names), ([], None))

    def test_a_stop_latched_while_a_request_was_being_prepared_sends_nothing(self):
        # Another thread's request failed while this one was asking how much to hold.
        for latch in ('fatal', 'stopped'):
            with self.subTest(latch=latch):
                fake = self.answering({'ok': True, 'text': 'synthetic'})
                bridge = self.bridge()
                prepare = bridge._prepare

                def prepared_while_another_request_failed(request):
                    tokens = prepare(request)
                    if latch == 'fatal':
                        bridge.fatal_code = 'BRIDGE_TIMEOUT'
                    else:
                        bridge.stop_reason = 'HTTP_401'
                        bridge.stopped.set()
                    return tokens

                with patch.object(bridge, '_prepare', prepared_while_another_request_failed):
                    with self.assertRaisesRegex(common.EvalError, '^BRIDGE_TIMEOUT$' if latch == 'fatal' else '^EGRESS_STOPPED$'):
                        bridge.call('draft', {'case_id': 'synthetic'}, [])
                self.assertEqual((fake.started, self.held()), (0, 0))

    def test_each_request_gets_its_own_reservation_id(self):
        fake = self.answering({'ok': True, 'text': 'synthetic'})
        bridge = self.bridge()
        for index in range(3):
            bridge.call('draft', {'case_id': f'synthetic-{index}'}, [])
        ids = [frame['reservation']['id'] for frame, _ in fake.requests if 'reservation' in frame]
        self.assertEqual(len(set(ids)), 3)
        self.assertEqual(self.held(), 0)

    def test_a_bridge_built_before_prepare_is_never_given_the_request(self):
        # It ignores `prepare` and, with no audit file named, answers that it has none.
        fake = self.answering({'ok': False, 'error': {'code': 'audit_unavailable'}}, prepares=False)
        bridge = self.bridge()
        for _ in range(2):
            with self.assertRaisesRegex(common.EvalError, '^BRIDGE_AUDIT_UNAVAILABLE$'):
                bridge.call('draft', {'case_id': 'synthetic'}, [])
        self.assertEqual((len(fake.requests), fake.requests[0][0]['prepare'], bridge.fatal_code, self.held()),
                         (1, True, 'BRIDGE_AUDIT_UNAVAILABLE', 0))

    def test_a_prepare_answer_that_names_no_usable_amount_is_fatal(self):
        base = {'ok': True, 'prepared': True, 'dispatched': False, 'reservation_tokens': 100, 'completion_limit': common.COMPLETION_LIMIT}
        for name, change in (('no amount', {'reservation_tokens': None}), ('zero', {'reservation_tokens': 0}),
                             ('boolean', {'reservation_tokens': True}), ('fraction', {'reservation_tokens': 1.5}),
                             ('text', {'reservation_tokens': '100'}), ('not marked prepared', {'prepared': None}),
                             ('marked dispatched', {'dispatched': True}), ('another limit', {'completion_limit': 4096}),
                             ('no limit repeated', {'completion_limit': None}), ('an ordinary answer', {'prepared': None, 'text': 'synthetic'})):
            with self.subTest(name):
                fake = self.answering(base | change, prepares=False)
                bridge = self.bridge()
                for _ in range(2):
                    with self.assertRaisesRegex(common.EvalError, '^BRIDGE_PREPARE_INVALID$'):
                        bridge.call('draft', {'case_id': 'synthetic'}, [])
                self.assertEqual((len(fake.requests), bridge.fatal_code, self.held()), (1, 'BRIDGE_PREPARE_INVALID', 0))

    def test_a_prepare_refusal_or_error_is_handled_like_any_other_answer(self):
        for error, raised, stop, fatal in (
                ({'code': 'approval_required'}, 'APPROVAL_DENIED', 'APPROVAL_DENIED', None),
                ({'code': 'origin_not_authorized'}, 'BRIDGE_ORIGIN_NOT_AUTHORIZED', None, 'BRIDGE_ORIGIN_NOT_AUTHORIZED'),
                ({'code': 'invalid_prepare_request'}, 'BRIDGE_INVALID_PREPARE_REQUEST', None, 'BRIDGE_INVALID_PREPARE_REQUEST'),
                ({'code': 'some_case_specific_problem'}, 'BRIDGE_REQUEST_FAILED', None, None)):
            with self.subTest(error=error):
                fake = self.answering({'ok': False, 'error': error}, prepares=False)
                bridge = self.bridge()
                with self.assertRaisesRegex(common.EvalError, '^' + raised + '$'):
                    bridge.call('draft', {'case_id': 'synthetic'}, [])
                if stop or fatal:
                    with self.assertRaisesRegex(common.EvalError, '^' + ('EGRESS_STOPPED' if stop else fatal) + '$'):
                        bridge.call('draft', {'case_id': 'synthetic'}, [])
                self.assertEqual((len(fake.requests), bridge.stop_reason, bridge.fatal_code, self.held()), (1, stop, fatal, 0))

    def test_an_answer_that_does_not_repeat_the_limit_is_fatal(self):
        # A bridge that took the request but did not apply the limit sent it unbounded.
        for name, answer in (('success', {'ok': True, 'text': 'synthetic'}),
                             ('an error that would otherwise let the run go on', {'ok': False, 'error': {'code': 'transport_failed'}}),
                             ('another limit', {'ok': True, 'text': 'synthetic', 'completion_limit': 4096})):
            with self.subTest(name):
                fake = self.answering(answer, repeats_limit=False)
                bridge = self.bridge()
                for _ in range(2):
                    with self.assertRaisesRegex(common.EvalError, '^BRIDGE_LIMIT_NOT_APPLIED$'):
                        bridge.call('draft', {'case_id': 'synthetic'}, [])
                self.assertEqual((fake.started, bridge.fatal_code), (1, 'BRIDGE_LIMIT_NOT_APPLIED'))

    def test_a_refusal_keeps_its_reason_even_when_the_limit_is_not_repeated(self):
        self.answering({'ok': False, 'error': {'code': 'http_status', 'http_status': 401}}, repeats_limit=False)
        bridge = self.bridge()
        with self.assertRaisesRegex(common.StopEgress, '^HTTP_401$'):
            bridge.call('draft', {'case_id': 'synthetic'}, [])
        self.assertEqual((bridge.stop_reason, bridge.fatal_code), ('HTTP_401', None))

    def test_the_new_bridge_refusals_are_fatal(self):
        for code in ('invalid_prepare_request', 'completion_limit_required', 'invalid_completion_limit',
                     'reservation_required', 'invalid_reservation', 'reservation_insufficient'):
            with self.subTest(code=code):
                fake = self.answering({'ok': False, 'error': {'code': code}})
                bridge = self.bridge()
                for _ in range(2):
                    with self.assertRaisesRegex(common.EvalError, '^BRIDGE_' + code.upper() + '$'):
                        bridge.call('draft', {'case_id': 'synthetic'}, [])
                self.assertEqual((fake.started, bridge.fatal_code), (1, 'BRIDGE_' + code.upper()))

    def test_a_request_that_timed_out_keeps_its_hold(self):
        # Killing a wrapper does not prove its child never wrote the dispatch line and sent the request.
        def late(frame):
            raise subprocess.TimeoutExpired('synthetic-bridge', 1)

        fake = self.answering(late)
        bridge = self.bridge(timeout=1)
        with self.assertRaisesRegex(common.EvalError, '^BRIDGE_TIMEOUT$'):
            bridge.call('draft', {'case_id': 'synthetic'}, [])
        self.assertEqual((fake.started, fake.killed, self.held(), bridge.fatal_code), (1, 1, 100, 'BRIDGE_TIMEOUT'))

    def test_a_bridge_that_could_not_start_holds_nothing(self):
        fake = self.answering({'ok': True, 'text': 'synthetic'}, fails_to_start=True)
        bridge = self.bridge()
        with self.assertRaisesRegex(common.EvalError, '^BRIDGE_START_FAILED$'):
            bridge.call('draft', {'case_id': 'synthetic'}, [])
        self.assertEqual((fake.started, self.held(), bridge.fatal_code), (0, 0, 'BRIDGE_START_FAILED'))

    def test_a_prepare_whose_process_failed_is_not_trusted(self):
        # The amount is a usable one, but the process that named it ended with an error.
        class Process:
            returncode = 1

            def communicate(self, request, timeout):
                frame = json.loads(request)
                return json.dumps({'id': frame['id'], 'ok': True, 'prepared': True, 'dispatched': False,
                                   'reservation_tokens': 100, 'completion_limit': frame['completion_limit']}), ''

        fake = FakeBridgeProcesses(Process, prepares=False)
        with patch.object(common.subprocess, 'Popen', fake):
            bridge = self.bridge()
            for _ in range(2):
                with self.assertRaisesRegex(common.EvalError, '^BRIDGE_EXIT_FAILED$'):
                    bridge.call('draft', {'case_id': 'synthetic'}, [])
        self.assertEqual((len(fake.requests), fake.started, bridge.fatal_code, self.held()), (1, 0, 'BRIDGE_EXIT_FAILED', 0))

    def test_a_cooldown_turn_prepares_once_and_takes_no_second_hold(self):
        class Cooling(common.DispatchPolicy):
            turns = 0

            def before_dispatch(self, wait=True):
                stats = super().before_dispatch(wait)
                if not wait and not self.turns:
                    # Another request's failure landed between the wait and the start.
                    self.turns, stats['cooldown_remaining_seconds'] = 1, 1.0
                return stats

        self.policy = Cooling([self.root / 'dispatch.jsonl'], token_limit=1000)
        fake = self.answering({'ok': True, 'text': 'synthetic'})
        self.bridge().call('draft', {'case_id': 'synthetic'}, [])
        self.assertEqual(([bool(frame.get('prepare')) for frame, _ in fake.requests], self.policy.turns, self.held()),
                         ([True, False], 1, 0))

    def test_a_local_request_is_not_prepared_and_holds_nothing(self):
        fake = self.answering({'ok': True, 'result': {'context': [], 'retrieved_ids': []}})
        bridge = common.Bridge(['synthetic-bridge'], KEY, approved=True)
        bridge.select_context({'case_id': 'synthetic'}, [])
        bridge.call('tool', {'case_id': 'synthetic'}, [], tool='search_history')
        self.assertEqual(len(fake.requests), 2)
        self.assertTrue(all({'prepare', 'completion_limit', 'reservation'}.isdisjoint(frame) for frame, _ in fake.requests))

    def test_a_policy_that_does_not_read_the_file_the_bridge_writes_sends_nothing(self):
        # A hold is let go when the bridge process ends, because its dispatch line then holds it.
        # A policy that reads another file would never see that line.
        fake = self.answering({'ok': True, 'text': 'synthetic'})
        written, other = self.root / 'dispatch.jsonl', self.root / 'other.jsonl'
        written.write_text('', encoding='utf-8')
        other.write_text('', encoding='utf-8')
        for name, paths in (('another file', [other]), ('the written file is not the last', [written, other])):
            with self.subTest(name):
                bridge = common.Bridge(['synthetic-bridge'], KEY, approved=True, audit_path=written,
                                       dispatch_policy=common.DispatchPolicy(paths, token_limit=1000))
                for _ in range(2):
                    with self.assertRaisesRegex(common.EvalError, '^DISPATCH_POLICY_REQUIRED$'):
                        bridge.call('draft', {'case_id': 'synthetic'}, [])
                self.assertEqual((fake.requests, bridge.fatal_code), ([], 'DISPATCH_POLICY_REQUIRED'))
        # A resumed run reads the earlier ledgers first and the one it writes last.
        bridge = common.Bridge(['synthetic-bridge'], KEY, approved=True, audit_path=written,
                               dispatch_policy=common.DispatchPolicy([other, written], token_limit=1000))
        self.assertEqual(bridge.call('draft', {'case_id': 'synthetic'}, [])['text'], 'synthetic')
        self.assertEqual(fake.started, 1)

    def test_a_ledger_with_a_request_that_held_nothing_and_reported_no_usage_sends_nothing(self):
        # Written by a bridge from before reservations: nothing bounds what that request cost.
        fake = self.answering({'ok': True, 'text': 'synthetic'})
        (self.root / 'dispatch.jsonl').write_text(json.dumps({'event': 'dispatch', 'request_id': 'synthetic-old'}) + '\n',
                                                  encoding='utf-8')
        bridge = self.bridge()
        with self.assertRaisesRegex(common.StopEgress, '^UNRESERVED_DISPATCH$'):
            bridge.call('draft', {'case_id': 'synthetic'}, [])
        with self.assertRaisesRegex(common.StopEgress, '^EGRESS_STOPPED$'):
            bridge.call('draft', {'case_id': 'synthetic'}, [])
        # Not even the offline prepare was started.
        self.assertEqual((fake.requests, bridge.stop_reason, bridge.stopped.is_set()), ([], 'UNRESERVED_DISPATCH', True))

    def test_a_script_bridge_is_prepared_then_given_the_reserved_request(self):
        script, log = self.root / 'bridge.py', self.root / 'requests.jsonl'
        script.write_text(FAKE_BRIDGE + "open(sys.argv[1],'a',encoding='utf-8').write(json.dumps(r)+'\\n')\n"
                          "answer({'id':r['id'],'ok':True,'text':'synthetic'})\n", encoding='utf-8')
        bridge = common.Bridge([sys.executable, '-B', str(script), str(log)], KEY, approved=True, dispatch_policy=self.policy)
        self.assertEqual(bridge.call('draft', {'case_id': 'synthetic'}, [])['text'], 'synthetic')
        [request] = [json.loads(line) for line in log.read_text(encoding='utf-8').splitlines()]
        self.assertEqual((request['completion_limit'], request['reservation']['tokens']), (common.COMPLETION_LIMIT, 1))


class McpFakeProcessTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix='soul-reservation-synthetic-')
        self.addCleanup(folder.cleanup)
        self.policy = common.DispatchPolicy([Path(folder.name) / 'dispatch.jsonl'], token_limit=1000)
        environment = patch.dict(os.environ, {KEY: 'synthetic-only'})
        environment.start()
        self.addCleanup(environment.stop)
        self.frames = []

    def run_with(self, answer, prepares=True, repeats_limit=True, prepare_exit=0):
        def run(command, **kwargs):
            frame = json.loads(kwargs['input'])
            # Names only, never values: a failed assertion prints what it compared.
            self.frames.append((frame, None if kwargs.get('env') is None else sorted(kwargs['env'])))
            if frame.get('prepare') and prepares:
                value = {'id': frame['id'], 'ok': True, 'prepared': True, 'dispatched': False, 'reservation_tokens': 100,
                         'completion_limit': frame['completion_limit']}
            else:
                if isinstance(answer, BaseException):
                    raise answer
                value = {'id': frame['id']} | answer | (
                    {'completion_limit': frame['completion_limit']} if repeats_limit and 'completion_limit' in frame else {})
            return subprocess.CompletedProcess(command, prepare_exit if frame.get('prepare') else 0, json.dumps(value), '')

        patched = patch('mcp_server.subprocess.run', side_effect=run)
        patched.start()
        self.addCleanup(patched.stop)

    def bridge(self):
        return mcp_server.StdioBridge(['synthetic-bridge'], KEY, True, {'names': [], 'accounts': []}, None, self.policy)

    def draft(self, bridge):
        return bridge.call('tool', {'case_id': 'synthetic'}, [], tool='draft_reply')

    def test_prepare_gets_no_key_and_the_draft_is_sent_with_what_it_holds(self):
        self.run_with({'ok': True, 'text': 'synthetic'})
        self.assertEqual(self.draft(self.bridge())['text'], 'synthetic')
        (prepare, prepare_environment), (dispatch, dispatch_environment) = self.frames
        self.assertTrue({'audit_path', 'api_key_env', 'reservation'}.isdisjoint(prepare))
        self.assertNotIn(KEY, prepare_environment)
        self.assertIsNone(dispatch_environment)
        self.assertEqual((dispatch['completion_limit'], dispatch['reservation']['tokens']), (common.COMPLETION_LIMIT, 100))
        self.assertEqual(self.policy.snapshot()['reserved_tokens'], 0)

    def test_prepare_gets_no_key_whatever_the_case_of_its_name(self):
        name = 'Synthetic_Reservation_Mixed_Key'
        with patch.dict(os.environ, {name: 'synthetic-only'}):
            self.run_with({'ok': True, 'text': 'synthetic'})
            bridge = mcp_server.StdioBridge(['synthetic-bridge'], name, True, {'names': [], 'accounts': []}, None, self.policy)
            self.draft(bridge)
        (_, prepare_names), (_, dispatch_names) = self.frames
        self.assertEqual(([found for found in prepare_names if found.upper() == name.upper()], dispatch_names), ([], None))

    def test_an_older_bridge_an_unusable_prepare_and_an_unapplied_limit_are_fatal(self):
        for name, kwargs, code, frames in (
                ('older bridge', dict(answer={'ok': False, 'error': {'code': 'audit_unavailable'}}, prepares=False), 'BRIDGE_AUDIT_UNAVAILABLE', 1),
                ('unusable prepare', dict(answer={'ok': True, 'text': 'synthetic'}, prepares=False), 'BRIDGE_PREPARE_INVALID', 1),
                ('limit not applied', dict(answer={'ok': True, 'text': 'synthetic'}, repeats_limit=False), 'BRIDGE_LIMIT_NOT_APPLIED', 2),
                ('reservation refused', dict(answer={'ok': False, 'error': {'code': 'reservation_insufficient'}}), 'BRIDGE_RESERVATION_INSUFFICIENT', 2)):
            with self.subTest(name):
                self.frames.clear()
                self.run_with(**kwargs)
                bridge = self.bridge()
                for _ in range(2):
                    with self.assertRaisesRegex(common.EvalError, '^' + code + '$'):
                        self.draft(bridge)
                self.assertEqual((len(self.frames), bridge.fatal_code), (frames, code))

    def test_a_prepare_whose_process_failed_is_not_trusted(self):
        self.run_with({'ok': True, 'text': 'synthetic'}, prepare_exit=1)
        bridge = self.bridge()
        for _ in range(2):
            with self.assertRaisesRegex(common.EvalError, '^BRIDGE_EXIT_FAILED$'):
                self.draft(bridge)
        self.assertEqual((len(self.frames), bridge.fatal_code, self.policy.snapshot()['reserved_tokens']), (1, 'BRIDGE_EXIT_FAILED', 0))

    def test_a_refusal_keeps_its_reason_even_when_the_limit_is_not_repeated(self):
        self.run_with({'ok': False, 'error': {'code': 'http_status', 'http_status': 401}}, repeats_limit=False)
        bridge = self.bridge()
        with self.assertRaisesRegex(common.StopEgress, '^HTTP_401$'):
            self.draft(bridge)
        self.assertEqual((bridge.stop_reason, bridge.fatal_code), ('HTTP_401', None))

    def test_a_policy_that_does_not_read_the_audit_file_sends_no_draft(self):
        self.run_with({'ok': True, 'text': 'synthetic'})
        elsewhere = self.policy.paths[0].with_name('other.jsonl')
        bridge = mcp_server.StdioBridge(['synthetic-bridge'], KEY, True, {'names': [], 'accounts': []}, elsewhere, self.policy)
        for _ in range(2):
            with self.assertRaisesRegex(common.EvalError, '^DISPATCH_POLICY_REQUIRED$'):
                self.draft(bridge)
        self.assertEqual((self.frames, bridge.fatal_code), ([], 'DISPATCH_POLICY_REQUIRED'))
        matching = mcp_server.StdioBridge(['synthetic-bridge'], KEY, True, {'names': [], 'accounts': []}, self.policy.paths[0], self.policy)
        self.assertEqual(self.draft(matching)['text'], 'synthetic')

    def test_a_ledger_with_a_request_that_held_nothing_and_reported_no_usage_sends_no_draft(self):
        self.run_with({'ok': True, 'text': 'synthetic'})
        self.policy.paths[0].write_text(json.dumps({'event': 'dispatch', 'request_id': 'synthetic-old'}) + '\n', encoding='utf-8')
        bridge = self.bridge()
        with self.assertRaisesRegex(common.StopEgress, '^UNRESERVED_DISPATCH$'):
            self.draft(bridge)
        with self.assertRaisesRegex(common.StopEgress, '^EGRESS_STOPPED$'):
            self.draft(bridge)
        # Only the offline prepare ran; the draft was never given to a bridge that could send it.
        self.assertEqual(([frame.get('prepare') for frame, _ in self.frames], bridge.stop_reason), ([True], 'UNRESERVED_DISPATCH'))

    def test_a_draft_that_timed_out_keeps_its_hold(self):
        self.run_with(subprocess.TimeoutExpired('synthetic-bridge', 240))
        bridge = self.bridge()
        with self.assertRaisesRegex(common.EvalError, '^BRIDGE_PROTOCOL_ERROR$'):
            self.draft(bridge)
        self.assertEqual(self.policy.snapshot()['reserved_tokens'], 100)


if __name__ == '__main__':
    unittest.main()
