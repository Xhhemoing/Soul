"""Synthetic-only replay-set tests; all generated bodies stay in temporary dirs."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
MODULE_PATH = Path(__file__).with_name('build_sets.py')
if MODULE_PATH.exists():
    spec = importlib.util.spec_from_file_location('build_sets', MODULE_PATH)
    replay = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(replay)
else:
    replay = None


def message(ident, second, scope='third_party', text='合成提问', conversation='qq:c2c:synthetic-a', sender=None):
    return {'type': 'message', 'id': str(ident), 'occurred_at': f'2025-10-24T10:{second // 60:02d}:{second % 60:02d}Z',
            'sender_scope': scope, 'conversation_id': conversation,
            'sender_id': sender or ('qq:uid:synthetic-owner' if scope == 'self' else 'qq:uid:synthetic-peer'),
            'text': text}


def write_input(path, messages):
    header = {'type': 'header', 'format': 'soul-import-v1', 'version': 1,
              'exported_at': '2025-10-25T12:00:00Z'}
    path.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in [header, *messages]), encoding='utf-8')


class ReplaySetsTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(replay, 'M1 replay-set implementation is missing')

    def test_merge_consecutive_sender_and_retain_actual_reference(self):
        rows = [message(1, 0, text='合成第一句'), message(2, 1, text='合成第二句'),
                message(3, 2, 'self', '可以的'), message(4, 3, 'self', '明天见'),
                message(5, 4, text='后来的消息')]
        cases = replay.build_cases(list(reversed(rows)))
        self.assertEqual(len(cases), 1)
        case = cases[0]
        self.assertEqual(case['track'], 'reply')
        self.assertEqual(case['reference'], '可以的\n明天见')
        self.assertEqual(case['reference_message_ids'], ['3', '4'])
        self.assertEqual(case['occurred_at'], '2025-10-24T10:00:02Z')
        self.assertEqual(case['context'][0]['text'], '合成第一句\n合成第二句')
        self.assertEqual(case['context'][0]['message_ids'], ['1', '2'])
        self.assertEqual(case['context'][0]['end_at'], '2025-10-24T10:00:01Z')
        self.assertEqual(len(case['contact_hash']), 64)
        self.assertNotIn('synthetic-peer', case['contact_hash'])
        self.assertEqual(cases, replay.build_cases(rows))

    def test_report_labels_follow_first_appearance_and_never_contain_the_digest(self):
        digests = [f'{i:064x}' for i in (5, 3, 5, 9, 3)] + [f'{i:064x}' for i in range(100, 124)]
        cases = [{'case_id': f'k{i}', 'contact_hash': digest} for i, digest in enumerate(digests)]
        labels = replay.contact_ids(cases)
        self.assertEqual(['p_a', 'p_b', 'p_a', 'p_c', 'p_b'], [labels[f'k{i}'] for i in range(5)])
        self.assertEqual(('p_z', 'p_aa'), (labels['k27'], labels['k28']))
        self.assertEqual(len(digests), len(labels))

    def test_context_is_twelve_rounds_in_same_conversation_strictly_before_target(self):
        rows = [message(i + 1, i, 'self' if i % 2 else 'third_party') for i in range(30)]
        rows += [message(100, 28, text='另一会话', conversation='qq:c2c:synthetic-b')]
        case = replay.build_cases(rows)[-1]
        self.assertEqual(len(case['context']), 12)
        self.assertEqual(case['context'][0]['message_ids'], ['18'])
        self.assertEqual(case['context'][-1]['message_ids'], ['29'])
        self.assertTrue(all(turn['end_at'] < case['occurred_at'] for turn in case['context']))
        self.assertFalse(any(turn['text'] == '另一会话' for turn in case['context']))

    def test_short_media_emoji_and_owner_without_peer_are_not_cases(self):
        rows = [message(1, 0, 'self', '只有本人')]
        for index, text in enumerate(['嗯', '🙂🙂', '[图片]', '[微笑][表情]', '  ', '可以🙂']):
            rows += [message(10 + index * 2, 2 + index * 2),
                     message(11 + index * 2, 3 + index * 2, 'self', text)]
        cases = replay.build_cases(rows)
        self.assertEqual([case['reference'] for case in cases], ['可以🙂'])

    def test_same_time_prompt_is_not_future_safe_context(self):
        self.assertEqual(replay.build_cases([message(1, 0), message(2, 0, 'self', '可以的')]), [])

    def test_pure_keycap_emoji_are_not_textual_replies(self):
        rows = [message(1, 0), message(2, 1, 'self', '1️⃣2️⃣')]
        self.assertEqual(replay.build_cases(rows), [])

    def test_exporter_fixture_preserves_group_sender_rounds(self):
        source = MODULE_PATH.parents[3] / 'fixtures' / 'synthetic-qq' / 'expected.jsonl'
        with tempfile.TemporaryDirectory(prefix='soul-sets-synthetic-') as temp:
            output = Path(temp) / 'sets'
            summary = replay.build_sets(source, output)
            self.assertEqual(summary['source_messages'], 7)
            self.assertEqual(summary['qualified_cases'], 2)
            self.assertIs(summary.get('test_reference_only'), True)
            cases = [json.loads(line) for name in ['dev.jsonl', 'test.jsonl']
                     for line in (output / name).read_text(encoding='utf-8').splitlines()]
            self.assertEqual(cases[0]['reference_message_ids'], ['7006'])
            self.assertEqual(cases[1]['reference_message_ids'], ['8002'])
            self.assertEqual(cases[1]['context'][-1]['message_ids'], ['8001'])

    def test_group_reply_targets_latest_other_sender_but_keeps_multispeaker_context(self):
        conversation = 'qq:group:synthetic-group'
        rows = [message(1, 0, conversation=conversation, sender='qq:uid:synthetic-alice'),
                message(2, 1, conversation=conversation, sender='qq:uid:synthetic-bob'),
                message(3, 2, conversation=conversation, sender='qq:uid:synthetic-bob'),
                message(4, 3, 'self', '合成回复', conversation)]
        case = replay.build_cases(rows)[0]
        self.assertEqual([turn['message_ids'] for turn in case['context']], [['1'], ['2', '3']])
        direct_bob = replay.build_cases([message(8, 0, sender='qq:uid:synthetic-bob'),
                                         message(9, 1, 'self', '合成回复')])[0]
        self.assertEqual(case['contact_hash'], direct_bob['contact_hash'])
        self.assertEqual(case['reference_message_ids'], ['4'])

    def test_numeric_source_ids_order_tied_messages_and_offsets_are_normalized(self):
        later = message(11, 1, 'self', '合成回复')
        later['occurred_at'] = '2025-10-24T18:00:01+08:00'
        cases = replay.build_cases([message(10, 0, text='第二句'), later, message(2, 0, text='第一句')])
        self.assertEqual(cases[0]['context'][0]['text'], '第一句\n第二句')
        self.assertEqual(cases[0]['occurred_at'], '2025-10-24T10:00:01Z')

    def test_rejects_invalid_messages_instead_of_filling_missing_values(self):
        invalid = []
        for field, value in [('occurred_at', None), ('occurred_at', 'not-a-time'),
                             ('occurred_at', '2025-10-24'), ('occurred_at', '1970-01-01T00:00:00Z'),
                             ('occurred_at', '2025-02-30T10:00:00Z'), ('sender_scope', 'unknown'),
                             ('id', ''), ('text', None), ('sender_id', 0)]:
            row = message(1, 0)
            row[field] = value
            invalid.append(row)
        missing = message(1, 0)
        del missing['occurred_at']
        invalid.append(missing)
        for row in invalid:
            with self.subTest(row=row), self.assertRaises(replay.BuildSetsError):
                replay.build_cases([row])
        with self.assertRaisesRegex(replay.BuildSetsError, 'DUPLICATE_SOURCE_KEY'):
            replay.build_cases([message(1, 0), message(1, 1)])
        with self.assertRaisesRegex(replay.BuildSetsError, 'SENDER_SCOPE_CONFLICT'):
            replay.build_cases([message(1, 0), message(2, 1, 'self', sender='qq:uid:synthetic-peer')])

    def test_time_split_keeps_equal_instants_together(self):
        rows = []
        for index in range(20):
            # Last four replies share a timestamp across distinct conversations.
            second = min(index, 16) * 2
            conversation = f'qq:c2c:synthetic-{index}'
            rows += [message(index * 2 + 1, second, conversation=conversation),
                     message(index * 2 + 2, second + 1, 'self', '合成回复', conversation)]
        with tempfile.TemporaryDirectory(prefix='soul-sets-synthetic-') as temp:
            source = Path(temp) / 'source.jsonl'
            write_input(source, rows)
            output = Path(temp) / 'sets'
            summary = replay.build_sets(source, output)
            dev = [json.loads(line) for line in (output / 'dev.jsonl').read_text(encoding='utf-8').splitlines()]
            test = [json.loads(line) for line in (output / 'test.jsonl').read_text(encoding='utf-8').splitlines()]
            self.assertEqual((len(dev), len(test)), (16, 4))
            self.assertLess(max(row['occurred_at'] for row in dev), min(row['occurred_at'] for row in test))
            self.assertEqual(summary['qualified_cases'], 20)
            self.assertEqual(summary['dev_candidates'], 16)
            self.assertEqual(summary['test_candidates'], 4)
            history = [json.loads(line) for line in (output / 'history.jsonl').read_text(encoding='utf-8').splitlines()]
            self.assertEqual(len(history), 40)
            self.assertTrue(all(row['type'] == 'message' for row in history))
            self.assertNotIn('合成回复', (output / 'summary.json').read_text(encoding='utf-8'))

    def test_caps_are_contact_stratified_and_deterministic(self):
        rows = []
        for index in range(500):
            contact = index % 4
            conversation = f'qq:c2c:synthetic-{contact}'
            rows += [message(index * 2 + 1, index * 2, conversation=conversation,
                             sender=f'qq:uid:synthetic-peer-{contact}'),
                     message(index * 2 + 2, index * 2 + 1, 'self', '合成回复', conversation)]
        with tempfile.TemporaryDirectory(prefix='soul-sets-synthetic-') as temp:
            source = Path(temp) / 'source.jsonl'
            write_input(source, rows)
            paths = [Path(temp) / 'first', Path(temp) / 'second']
            for output in paths:
                replay.build_sets(source, output)
            for name, expected in [('dev.jsonl', 240), ('test.jsonl', 60)]:
                content = (paths[0] / name).read_text(encoding='utf-8')
                cases = [json.loads(line) for line in content.splitlines()]
                self.assertEqual(len(cases), expected)
                self.assertEqual(len({case['contact_hash'] for case in cases}), 4)
                self.assertEqual(content, (paths[1] / name).read_text(encoding='utf-8'))

    def test_refuses_existing_output_and_all_worktree_destinations(self):
        with tempfile.TemporaryDirectory(prefix='soul-sets-synthetic-') as temp:
            source = Path(temp) / 'source.jsonl'
            write_input(source, [message(1, 0), message(2, 1, 'self', '合成回复')])
            output = Path(temp) / 'exists'
            output.mkdir()
            with self.assertRaisesRegex(replay.BuildSetsError, 'OUTPUT_EXISTS'):
                replay.build_sets(source, output)
            roots = subprocess.run(['git', '-C', str(MODULE_PATH.parents[3]), 'worktree', 'list', '--porcelain'],
                                   capture_output=True, text=True, encoding='utf-8', check=True)
            for line in roots.stdout.splitlines():
                if line.startswith('worktree '):
                    destination = Path(line[9:]) / '.soul-synthetic-sets-must-not-exist'
                    with self.assertRaisesRegex(replay.BuildSetsError, 'OUTPUT_INSIDE_REPOSITORY'):
                        replay.build_sets(source, destination)
                    self.assertFalse(destination.exists())

    def test_input_header_and_duplicate_json_fields_are_validated_before_output(self):
        with tempfile.TemporaryDirectory(prefix='soul-sets-synthetic-') as temp:
            source = Path(temp) / 'source.jsonl'
            for payload in ['{}\n', '{"type":"header","type":"message"}\n', 'not-json\n',
                            json.dumps(message(1, 0)) + '\n']:
                source.write_text(payload, encoding='utf-8')
                output = Path(temp) / 'never-created'
                with self.assertRaises(replay.BuildSetsError):
                    replay.build_sets(source, output)
                self.assertFalse(output.exists())

    def test_cli_builds_outside_repository_without_echoing_bodies(self):
        with tempfile.TemporaryDirectory(prefix='soul-sets-synthetic-') as temp:
            source = Path(temp) / 'source.jsonl'
            write_input(source, [message(1, 0), message(2, 1, 'self', '合成隐私正文')])
            output = Path(temp) / 'sets'
            result = subprocess.run([sys.executable, '-I', str(MODULE_PATH), '--input', str(source),
                                     '--output-dir', str(output)], capture_output=True, text=True, encoding='utf-8')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((output / 'test.jsonl').exists())
            self.assertNotIn('合成隐私正文', result.stdout + result.stderr)
            again = subprocess.run([sys.executable, '-I', str(MODULE_PATH), '--input', str(source),
                                    '--output-dir', str(output)], capture_output=True, text=True, encoding='utf-8')
            self.assertEqual(again.returncode, 1)
            self.assertIn('OUTPUT_EXISTS', again.stderr)


if __name__ == '__main__':
    unittest.main()
