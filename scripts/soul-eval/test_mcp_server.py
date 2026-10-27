"""Synthetic MCP adapter tests; no source data, credentials, or network."""
import unittest
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch
from mcp_server import SnapshotServer, StdioBridge
from eval_common import EvalError, StopEgress

class FakeBridge:
    def __init__(self): self.calls = []
    def call(self, operation, case, history, **kwargs):
        self.calls.append((operation, case, history, kwargs))
        return {'ok': True, 'result': {'executed': False, 'status': 'proposed'}}

class MCPTests(unittest.TestCase):
    def setUp(self):
        self.bridge = FakeBridge()
        self.server = SnapshotServer(self.bridge, [
            {'message_id':'old','contact_id':'c_a','timestamp':1,'is_owner':False,'text':'请回复'},
            {'message_id':'future','contact_id':'c_a','timestamp':10,'is_owner':True,'text':'未来答案'}], 10, False)
    def test_four_tools_are_discoverable(self):
        response = self.server.handle({'jsonrpc':'2.0','id':1,'method':'tools/list'})
        self.assertEqual({tool['name'] for tool in response['result']['tools']},
            {'search_history','get_person','draft_reply','propose_action'})
    def test_snapshot_is_time_safe_and_proposal_is_forwarded_only(self):
        self.server.handle({'jsonrpc':'2.0','id':2,'method':'tools/call',
            'params':{'name':'propose_action','arguments':{'action':'send'}}})
        call = self.bridge.calls[0]
        self.assertEqual([row['message_id'] for row in call[2]], ['old'])
        self.assertEqual(call[3]['tool'], 'propose_action')
    def test_draft_needs_explicit_egress_approval(self):
        response = self.server.handle({'jsonrpc':'2.0','id':3,'method':'tools/call',
            'params':{'name':'draft_reply','arguments':{'target_message_id':'old'}}})
        self.assertTrue(response['result']['isError'])
        self.assertFalse(self.bridge.calls)

    def test_actual_stdio_utf8_chinese_bytes_reach_rust_without_credentials(self):
        root = Path(__file__).resolve().parents[2]
        binary = root / 'target' / 'debug' / 'examples' / ('soul_eval_bridge.exe' if os.name == 'nt' else 'soul_eval_bridge')
        self.assertTrue(binary.is_file(), 'Build the production soul_eval_bridge example before this integration test.')
        messages = [
            {'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2024-11-05'}},
            {'jsonrpc':'2.0','id':2,'method':'tools/call','params':{'name':'search_history',
                'arguments':{'query':'中文消息，帮我找好的！','contact_id':'c_a'}}},
        ]
        wire = ''.join(json.dumps(item,ensure_ascii=False)+'\n' for item in messages).encode('utf-8')
        environment = dict(os.environ, PYTHONIOENCODING='cp1252:surrogateescape')
        environment.pop('SOUL_MCP_SYNTHETIC_NO_KEY',None)
        completed = subprocess.run([sys.executable,'-B',str(root/'scripts/soul-eval/mcp_server.py'),
            '--snapshot',str(root/'fixtures/synthetic-qq/expected.jsonl'),'--cutoff','1800000000',
            '--bridge-command',json.dumps([str(binary)]),'--key-env','SOUL_MCP_SYNTHETIC_NO_KEY'],
            input=wire,capture_output=True,timeout=12,env=environment,check=False)
        self.assertEqual(completed.returncode,0,completed.stderr.decode('utf-8',errors='replace'))
        responses = [json.loads(line) for line in completed.stdout.decode('utf-8').splitlines()]
        self.assertEqual(len(responses),2)
        self.assertFalse(responses[1]['result']['isError'])
        payload = json.loads(responses[1]['result']['content'][0]['text'])
        self.assertTrue(payload['ok'])
        self.assertTrue(any('好的' in row['text'] for row in payload['result']))

    def test_fixed_fatal_bridge_errors_preserve_cause_and_stop_new_processes(self):
        case={'case_id':'fixed','as_of':10,'context':[]}
        for code in ('not_configured','transport_failed','invalid_request'):
            with self.subTest(code=code):
                bridge=StdioBridge(['synthetic-bridge'],'SOUL_MCP_SYNTHETIC_NO_KEY',False,{'names':[],'accounts':[]})
                envelope={'id':None if code == 'invalid_request' else 'fixed','ok':False,'error':{'code':code}}
                completed=subprocess.CompletedProcess([],0,json.dumps(envelope),'')
                with patch('mcp_server.subprocess.run',return_value=completed) as run:
                    for _ in range(2):
                        with self.assertRaisesRegex(EvalError,'^BRIDGE_'+code.upper()+'$'):
                            bridge.call('tool',case,[],tool='search_history')
                    self.assertEqual(run.call_count,1)
                self.assertEqual(bridge.fatal_code,'BRIDGE_'+code.upper())

    def test_401_cause_survives_later_calls_without_spawning(self):
        bridge=StdioBridge(['synthetic-bridge'],'SOUL_MCP_SYNTHETIC_NO_KEY',False,{'names':[],'accounts':[]})
        case={'case_id':'fixed','as_of':10,'context':[]}
        completed=subprocess.CompletedProcess([],0,json.dumps({'id':'fixed','ok':False,
            'error':{'code':'http_status','http_status':401}}),'')
        with patch('mcp_server.subprocess.run',return_value=completed) as run:
            with self.assertRaisesRegex(StopEgress,'^HTTP_401$'):
                bridge.call('tool',case,[],tool='search_history')
            with self.assertRaisesRegex(StopEgress,'^EGRESS_STOPPED$'):
                bridge.call('tool',case,[],tool='search_history')
            self.assertEqual(run.call_count,1)
        self.assertTrue(bridge.stopped)
        self.assertEqual(bridge.stop_reason,'HTTP_401')

    def test_approval_refusal_response_keeps_first_cause_after_stop(self):
        bridge=StdioBridge(['synthetic-bridge'],'SOUL_MCP_SYNTHETIC_NO_KEY',False,{'names':[],'accounts':[]})
        server=SnapshotServer(bridge,[],10,False)
        completed=subprocess.CompletedProcess([],0,json.dumps({'id':'mcp_1','ok':False,
            'error':{'code':'generation_refused'}}),'')
        message={'jsonrpc':'2.0','id':1,'method':'tools/call',
            'params':{'name':'search_history','arguments':{'query':'合成查询'}}}
        with patch('mcp_server.subprocess.run',return_value=completed) as run:
            first=server.handle(message)['result']
            second=server.handle(dict(message,id=2))['result']
            self.assertEqual(run.call_count,1)
        self.assertEqual(first['content'][0]['text'],'APPROVAL_DENIED')
        self.assertEqual(second['content'][0]['text'],'EGRESS_STOPPED')
        self.assertEqual(first['stop_reason'],'APPROVAL_DENIED')
        self.assertEqual(second['stop_reason'],'APPROVAL_DENIED')

if __name__ == '__main__': unittest.main()
