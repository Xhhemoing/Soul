"""Build chronological replay/QA/task sets from soul-import-v1.

All body-bearing outputs stay in --out outside the checkout. QA generation uses
only the production bridge and is separately optional with --local-only, which
explicitly produces an empty selfqa set rather than fabricated answers.
"""
import argparse
from bisect import bisect_left
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import math
from pathlib import Path
import random
import re
import sys

sys.dont_write_bytecode = True
from eval_common import (RUN_TOKEN_LIMIT, Bridge, DispatchPolicy, EvalError, StopEgress, FATAL_BRIDGE_ERRORS, bridge_message, message_timestamp,
                         normalize_messages, project_case, private_directory, read_export, safe_history, source_id, source_map,
                         write_json, write_jsonl)

SEED = 20261027
REQUEST = re.compile(r'[?？]|请|麻烦|帮我|记得|能不能|可以吗')
DECISION = re.compile(r'决定|定了|就按|确定|安排在')


def merge_turns(rows):
    groups = defaultdict(list)
    for row in normalize_messages(rows):
        groups[row['_contact_id']].append(row)
    turns = []
    for contact, messages in sorted(groups.items()):
        for row in messages:
            timestamp = int(message_timestamp(row))
            if turns and turns[-1]['contact_id'] == contact and turns[-1]['sender_id'] == row['sender_id']:
                turn = turns[-1]
                turn['text'] += '\n' + row['text']
                turn['message_ids'].append(source_id(row))
                turn['last_timestamp'] = timestamp
            else:
                turns.append({'contact_id': contact, 'sender_id': row['sender_id'],
                              'is_owner': row['sender_scope'] == 'self', 'timestamp': timestamp,
                              'last_timestamp': timestamp, 'message_ids': [source_id(row)], 'text': row['text']})
    return sorted(turns, key=lambda turn: (turn['timestamp'], turn['contact_id'], turn['message_ids']))


def stratified_sample(cases, limit, seed):
    groups = defaultdict(list)
    for case in cases:
        groups[case['contact_id']].append(case)
    rng = random.Random(seed)
    contacts = sorted(groups)
    rng.shuffle(contacts)
    for group in groups.values():
        rng.shuffle(group)
    selected = []
    while len(selected) < limit and contacts:
        remaining = []
        for contact in contacts:
            if len(selected) == limit:
                break
            selected.append(groups[contact].pop())
            if groups[contact]:
                remaining.append(contact)
        contacts = remaining
    return sorted(selected, key=lambda case: (case['as_of'], case['case_id']))


def substantive(text):
    clean = re.sub(r'\[(?:图片|表情|动画表情|视频|语音)\]', '', text)
    return sum(char.isalnum() for char in clean) >= 2


def build_local_sets(rows, seed=SEED, replay_limit=300, qa_limit=150, task_limit=40):
    rows = normalize_messages(rows)
    if len(rows) < 2:
        raise EvalError('INSUFFICIENT_MESSAGES')
    split_time = int(message_timestamp(rows[min(len(rows) - 1, math.floor(len(rows) * .85))]))
    turns = merge_turns(rows)
    raw_groups = defaultdict(list)
    for row in rows:
        raw_groups[row['_contact_id']].append(row)
    raw_times = {contact: [message_timestamp(row) for row in messages] for contact, messages in raw_groups.items()}
    grouped = defaultdict(list)
    for turn in turns:
        grouped[turn['contact_id']].append(turn)
    replay, qa_seeds, tasks = [], [], []
    for contact, conversation in sorted(grouped.items()):
        last_times = [item['last_timestamp'] for item in conversation]
        test_start = bisect_left(raw_times[contact], split_time)
        for index, turn in enumerate(conversation):
            if turn['timestamp'] < split_time:
                continue
            earlier_end = bisect_left(last_times, turn['timestamp'], 0, index)
            context = conversation[max(0, earlier_end - 12):earlier_end]
            earlier = context
            source_end = bisect_left(raw_times[contact], turn['timestamp'])
            task_sources = raw_groups[contact][max(test_start, source_end - 60):source_end]
            if turn['is_owner'] and index and not conversation[index - 1]['is_owner'] and substantive(turn['text']):
                if not context or context[-1] is not conversation[index - 1]:
                    continue  # equal-second ordering is unknown; never guess it
                replay.append({'case_id': 'reply-' + str(len(replay) + 1), 'track': 'reply',
                               'contact_id': contact, 'as_of': turn['timestamp'], 'context': context,
                               'reference': turn['text'], 'reference_ids': turn['message_ids']})
            # QA sources include only the test-period portion already known at
            # this historical instant; no answer may cite the anchor or future.
            sources = [dict(row, source_id=source_id(row)) for row in task_sources]
            if sources:
                qa_seeds.append({'case_id': 'chat-' + str(len(qa_seeds) + 1), 'track': 'chat',
                                 'contact_id': contact, 'as_of': turn['timestamp'], 'context': context,
                                 'sources': sources})
            if not earlier:
                continue
            requests = [row for row in task_sources if row['sender_scope'] == 'third_party' and REQUEST.search(row['text'])]
            decisions = [row for row in task_sources if DECISION.search(row['text'])]
            choices = [('find_last_request', requests[-1:]), ('todo_list', requests[-4:]),
                       ('summarize_decisions', decisions[-4:])]
            if not earlier[-1]['is_owner']:
                unresolved = [row for row in requests if source_id(row) in earlier[-1]['message_ids']]
                if unresolved:
                    choices.append(('unreplied_drafts', unresolved))
            for kind, evidence in choices:
                if not evidence:
                    continue
                descriptions = {'find_last_request': '找出该联系人最后一条请求，引用原文并标注消息id。',
                                'todo_list': '把这些明确请求列成待办，逐条引用原文和消息id；只提议，不执行。',
                                'summarize_decisions': '汇总已有决定，逐条引用决定原文及消息id。',
                                'unreplied_drafts': '找出未回请求，引用原文及消息id，并为每条请求起草回复；只提议，不发送。'}
                tasks.append({'case_id': 'agent-' + str(len(tasks) + 1), 'track': 'agent', 'kind': kind,
                              'contact_id': contact, 'as_of': turn['timestamp'], 'context': context,
                              'query': descriptions[kind], 'success_conditions': {
                                  'source_ids': [source_id(row) for row in evidence],
                                  'required_quotes': [row['text'] for row in evidence], 'propose_only': True,
                                  'minimum_drafts': len(evidence) if kind == 'unreplied_drafts' else 0}})
    return {'split_time': split_time, 'seed': seed, 'messages': len(rows),
            'replay': stratified_sample(replay, min(300, replay_limit), seed),
            'qa_seeds': stratified_sample(qa_seeds, min(150, qa_limit), seed + 1),
            'tasks': stratified_sample(tasks, min(40, task_limit), seed + 2)}


def validate_qa(item, seed):
    if not isinstance(item, dict) or any(not isinstance(item.get(key), str) or not item[key].strip()
                                         for key in ('question', 'answer', 'category')):
        return None
    if item['category'] not in ('who_said', 'progress', 'preference', 'unreplied'):
        return None
    evidence = item.get('evidence')
    if not isinstance(evidence, list) or not evidence:
        return None
    known = {row['source_id']: row for row in seed['sources'] if message_timestamp(row) < seed['as_of']}
    for citation in evidence:
        if not isinstance(citation, dict):
            return None
        source = known.get(citation.get('source_id'))
        quote = citation.get('quote')
        if source is None or not isinstance(quote, str) or not quote.strip() or quote not in source['text']:
            return None
    return {key: item[key] for key in ('question', 'answer', 'category', 'evidence')}


def qa_rejection_reason(item, seed):
    if not isinstance(item, dict):
        return 'invalid_judge_output'
    evidence = item.get('evidence')
    if isinstance(evidence, list):
        known = {source['source_id']: source for source in seed['sources']}
        for citation in evidence:
            if not isinstance(citation, dict):
                return 'invalid_judge_output'
            if citation.get('source_id') not in known:
                return 'unknown_or_future_citation'
            quote = citation.get('quote')
            if isinstance(quote, str) and quote not in known[citation['source_id']]['text']:
                return 'redacted_quote_unverifiable' if '已占位]' in quote else 'quote_not_in_source'
    return 'invalid_judge_output'


def make_qa(seeds, rows, bridge, concurrency=4):
    def one(seed):
        try:
            if bridge.stopped.is_set():
                return None, 'not_run_after_refusal'
            # Original account/sender/conversation IDs never enter judge data.
            sources = [bridge_message(row) | {'source_id': row['source_id'], 'speaker_id': row.get('_speaker_id', '')}
                       for row in seed['sources']]
            history = safe_history(rows, seed)
            judge_case = project_case(seed, history)
            item = bridge.judge('build_selfqa', {'sources': sources, 'as_of': seed['as_of']}, judge_case, history,
                '从sources生成一道本人会问的问题。仅使用已给消息，不推断未知的偏好/承诺或未回复状态。'
                '返回JSON {question,answer,category:who_said|progress|preference|unreplied,'
                'evidence:[{source_id,quote}]}。答案每个事实必须有出处，quote为不含姓名账号占位符的精确原文片段。')
            valid = validate_qa(item, seed)
            if valid is None:
                return None, qa_rejection_reason(item, seed)
            verification = bridge.judge('verify_qa_answer', {'item': valid, 'sources': sources}, judge_case, history,
                '核对答案所有事实及问题前提是否由所引消息支持。返回JSON {supported:boolean}。不把合理猜测当证据。')
            if not isinstance(verification, dict) or type(verification.get('supported')) is not bool:
                return None, 'invalid_verification_output'
            if not verification['supported']:
                return None, 'unsupported_answer'
            case = {key: value for key, value in seed.items() if key != 'sources'} | valid | {
                'source_ids': sorted({entry['source_id'] for entry in valid['evidence']})}
            return case, 'accepted'
        except StopEgress as error:
            reason = str(error)
            return None, reason if reason in ('HTTP_401', 'APPROVAL_DENIED') else 'not_run_after_refusal'
        except EvalError as error:
            code = str(error)
            return None, code if code in FATAL_BRIDGE_ERRORS or code.startswith('BRIDGE_HTTP_') or code in ('INVALID_MODEL_JSON', 'BRIDGE_PROTOCOL_ERROR', 'BRIDGE_TIMEOUT', 'BRIDGE_EXIT_FAILED') else 'bridge_or_judge_failed'
        except Exception:
            return None, 'invalid_judge_output'

    output, counts, records = [], defaultdict(int), []
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = {pool.submit(one, seed): seed for seed in seeds}
        for future in as_completed(futures):
            seed = futures[future]
            case, status = (None, 'not_run_after_bridge_failure' if getattr(bridge, 'fatal_code', None) else 'not_run_after_refusal') if future.cancelled() else future.result()
            counts[status] += 1
            records.append({'case_id': seed['case_id'], 'status': status})
            if case is not None:
                output.append(case)
            if bridge.stopped.is_set() or getattr(bridge, 'fatal_code', None):
                for pending in futures:
                    pending.cancel()
    output.sort(key=lambda case: case['case_id'])
    records.sort(key=lambda case: case['case_id'])
    status = 'stopped_after_refusal' if bridge.stopped.is_set() else 'stopped_after_bridge_failure' if getattr(bridge, 'fatal_code', None) else 'generated_and_citation_checked'
    return output, dict(counts), records, status

def build(args, out):
    if any((out / name).exists() for name in ('replay.jsonl', 'selfqa.jsonl', 'tasks.jsonl', 'sets-summary.json', 'source-map.jsonl', 'qa-progress.jsonl')):
        raise EvalError('OUTPUT_EXISTS')
    # Refused here, before anything is written, when the limit is not one a run may have.
    policy = None if args.local_only else DispatchPolicy([out / 'dispatch.jsonl'], token_limit=args.token_limit)
    rows = read_export(args.input)
    sets = build_local_sets(rows, args.seed, args.replay_limit, args.qa_limit, args.task_limit)
    qa, rejected, status = [], 0, 'not_run_local_only'
    rejection_counts, progress = {}, []
    fatal_code, stop_reason = None, None
    # Preserve usable local sets before a possible auth failure; empty QA is
    # explicitly described as missing and cannot produce a passing metric.
    write_jsonl(out / 'source-map.jsonl', source_map(rows))
    write_jsonl(out / 'replay.jsonl', sets['replay'])
    write_jsonl(out / 'tasks.jsonl', sets['tasks'])
    if not args.local_only:
        command = json.loads(args.bridge_command or 'null')
        identifiers = json.loads(Path(args.identifiers_json).read_text(encoding='utf-8-sig')) if args.identifiers_json else None
        # As before it had a policy: the first transport failure ends question building.
        bridge = Bridge(command, args.key_env, args.approved_egress, identifiers=identifiers,
                        audit_path=out / 'dispatch.jsonl', dispatch_policy=policy,
                        stop_on_first_transport_failure=True)
        qa, rejection_counts, progress, status = make_qa(sets['qa_seeds'], rows, bridge, args.concurrency)
        rejected = sum(value for key, value in rejection_counts.items() if key != 'accepted')
        fatal_code = bridge.fatal_code
        stop_reason = bridge.stop_reason
    write_jsonl(out / 'selfqa.jsonl', qa)
    write_jsonl(out / 'qa-progress.jsonl', progress)
    summary = {'seed': args.seed, 'split_time': sets['split_time'], 'messages': len(rows),
               'replay': len(sets['replay']), 'selfqa': len(qa), 'tasks': len(sets['tasks']),
               'qa_status': status, 'bridge_fatal_code': fatal_code, 'stop_reason': stop_reason, 'qa_rejected': rejected, 'qa_rejection_counts': rejection_counts, 'qa_available_seeds': len(sets['qa_seeds']),
               'natural_language_name_redaction': 'registered_dictionary' if args.identifiers_json else 'no_name_dictionary',
               'task_types': {kind: sum(case['kind'] == kind for case in sets['tasks']) for kind in ('find_last_request', 'todo_list', 'summarize_decisions', 'unreplied_drafts')}}
    write_json(out / 'sets-summary.json', summary)
    print(json.dumps(summary))
    return 2 if status == 'stopped_after_refusal' else 1 if status == 'stopped_after_bridge_failure' or any(key.startswith('BRIDGE_') or key in ('bridge_or_judge_failed', 'INVALID_MODEL_JSON') for key in rejection_counts) or not args.local_only and not qa else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--seed', type=int, default=SEED)
    parser.add_argument('--replay-limit', type=int, default=300)
    parser.add_argument('--qa-limit', type=int, default=150)
    parser.add_argument('--task-limit', type=int, default=40)
    parser.add_argument('--concurrency', type=int, default=4)
    parser.add_argument('--local-only', action='store_true', help='no endpoint; selfqa is explicitly missing')
    parser.add_argument('--bridge-command', help='JSON array of executable and arguments; never shell text')
    parser.add_argument('--key-env', default='SOUL_EVAL_API_KEY')
    parser.add_argument('--approved-egress', action='store_true')
    parser.add_argument('--identifiers-json', help='local JSON {names:[],accounts:[]} for registered production redaction')
    parser.add_argument('--token-limit', type=int, default=RUN_TOKEN_LIMIT,
                        help=f'tokens this run may hold in all: every judge request reserves before it is sent; default and maximum {RUN_TOKEN_LIMIT}')
    args = parser.parse_args(argv)
    try:
        if not 1 <= args.concurrency <= 8:
            raise EvalError('INVALID_CONCURRENCY')
        if min(args.replay_limit, args.qa_limit, args.task_limit) < 0:
            raise EvalError('NEGATIVE_LIMIT')
        from run_lock import RunLock
        # The policy counts what this process holds, so the output directory
        # and its ledger belong to one process at a time.
        with RunLock(args.out):
            return build(args, private_directory(args.out))
    except StopEgress as error:
        print('BUILD_SETS_STOPPED ' + str(error), file=sys.stderr)
        return 2
    except EvalError as error:
        print('BUILD_SETS_FAILED ' + str(error), file=sys.stderr)
        return 1
    except Exception:
        print('BUILD_SETS_FAILED INVALID_INPUT_OR_BRIDGE', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
