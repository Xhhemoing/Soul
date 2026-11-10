"""Build local reply replay sets from a soul-import-v1 export.

No source is opened implicitly. Bodies are written only to a new directory
outside every linked worktree. history.jsonl contains normalized source messages;
consumers must select occurred_at < case.occurred_at before any retrieval.
"""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import unicodedata

sys.dont_write_bytecode = True
REPOSITORY = Path(__file__).resolve().parents[3]
MESSAGE_KEYS = frozenset(('type', 'id', 'occurred_at', 'sender_scope', 'conversation_id', 'sender_id', 'text'))
TIME_PATTERN = re.compile(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})\Z')
PLACEHOLDER = re.compile(r'\[(?:图片|表情|动画表情|视频|语音|文件|微笑|笑哭|大笑|捂脸|流泪|呲牙|偷笑|尴尬|发呆|撇嘴|色|得意|害羞|闭嘴|睡|大哭|惊讶|难过|酷|冷汗|抓狂|吐|可爱|白眼|傲慢|饥饿|困|惊恐|流汗|憨笑|悠闲|奋斗|咒骂|疑问|嘘|晕|折磨|衰|骷髅|敲打|再见|擦汗|抠鼻|鼓掌|坏笑|左哼哼|右哼哼|哈欠|鄙视|委屈|快哭了|阴险|亲亲|吓|可怜|拥抱|强|弱|握手|胜利|抱拳|勾引|拳头|差劲|爱你|NO|OK)\]')


class BuildSetsError(Exception):
    """Fixed diagnostic codes only: never include source values or bodies."""


def _instant(value):
    if not isinstance(value, str) or not TIME_PATTERN.fullmatch(value):
        raise BuildSetsError('BAD_TIME')
    try:
        instant = datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(timezone.utc)
    except (ValueError, OverflowError):
        raise BuildSetsError('BAD_TIME') from None
    if instant <= datetime(1970, 1, 1, tzinfo=timezone.utc):
        raise BuildSetsError('BAD_TIME')
    return instant


def _time_text(instant):
    value = instant.isoformat().replace('+00:00', 'Z')
    return value


def _identifier(value):
    return isinstance(value, str) and bool(value) and value == value.strip() and value.isprintable()


def _id_order(value):
    # Exported QQ message IDs are decimal integers. Natural ordering preserves
    # source order when several messages share QQ's one-second precision.
    return (0, int(value), value) if value.isascii() and value.isdecimal() else (1, value)


def _message_order(message):
    return (_instant(message['occurred_at']), message['conversation_id'], _id_order(message['id']))


def _normalize(messages):
    normalized, seen, scopes = [], set(), {}
    for row in messages:
        if not isinstance(row, dict) or set(row) != MESSAGE_KEYS or row.get('type') != 'message':
            raise BuildSetsError('INVALID_MESSAGE')
        if not all(_identifier(row[key]) for key in ('id', 'conversation_id', 'sender_id')):
            raise BuildSetsError('INVALID_IDENTIFIER')
        if row['sender_scope'] not in ('self', 'third_party') or not isinstance(row['text'], str):
            raise BuildSetsError('INVALID_MESSAGE')
        instant = _instant(row['occurred_at'])
        key = (row['conversation_id'], row['id'])
        if key in seen:
            raise BuildSetsError('DUPLICATE_SOURCE_KEY')
        seen.add(key)
        sender, scope = row['sender_id'], row['sender_scope']
        if sender in scopes and scopes[sender] != scope:
            raise BuildSetsError('SENDER_SCOPE_CONFLICT')
        scopes[sender] = scope
        normalized.append({**row, 'occurred_at': _time_text(instant)})
    return sorted(normalized, key=_message_order)


def _eligible(text):
    stripped = text.strip()
    # Symbols, emoji variation selectors and punctuation do not constitute a
    # textual reply. Known QQ textual media/face markers do not either.
    plain = re.sub(r'[0-9#*]\ufe0f?\u20e3', '', PLACEHOLDER.sub('', stripped))
    return len(''.join(stripped.split())) >= 2 and any(unicodedata.category(char)[0] in 'LN' for char in plain)


def _cases(normalized):
    conversations = defaultdict(list)
    for row in normalized:
        conversations[row['conversation_id']].append(row)
    candidates = []
    for conversation, messages in sorted(conversations.items()):
        turns = []
        for row in messages:
            if turns and turns[-1]['sender_id'] == row['sender_id']:
                turn = turns[-1]
                turn['text'] += '\n' + row['text']
                turn['message_ids'].append(row['id'])
                turn['end_at'] = row['occurred_at']
            else:
                turns.append({'sender_id': row['sender_id'], 'sender_scope': row['sender_scope'],
                              'occurred_at': row['occurred_at'], 'end_at': row['occurred_at'],
                              'text': row['text'], 'message_ids': [row['id']]})
        for index, turn in enumerate(turns):
            if turn['sender_scope'] != 'self' or index == 0 or not _eligible(turn['text']):
                continue
            previous = turns[index - 1]
            cutoff = _instant(turn['occurred_at'])
            # Same-second order is unknowable. A prompt containing any message
            # at the target instant cannot be used as strict historical input.
            if previous['sender_scope'] != 'third_party' or _instant(previous['end_at']) >= cutoff:
                continue
            context = [prior for prior in turns[max(0, index - 12):index]
                       if _instant(prior['end_at']) < cutoff]
            candidates.append({'track': 'reply', 'contact_hash': hashlib.sha256(previous['sender_id'].encode('utf-8')).hexdigest(),
                               'conversation_id': conversation, 'occurred_at': turn['occurred_at'],
                               'reference': turn['text'], 'reference_message_ids': list(turn['message_ids']),
                               'context': context})
    candidates.sort(key=lambda case: (_instant(case['occurred_at']), case['conversation_id'],
                                      _id_order(case['reference_message_ids'][0])))
    for index, case in enumerate(candidates, 1):
        case['case_id'] = f"reply-{index:06d}-{case['reference_message_ids'][0]}"
    return candidates


def build_cases(messages):
    """Validate source messages and return chronological reply cases, no I/O."""
    return _cases(_normalize(messages))


def contact_ids(cases):
    """Report label per case: p_a, p_b, ... in order of first appearance in this set.

    contact_hash is an unsalted digest of the peer uid, so whoever knows a uid can
    match it. It stays in the private set for sampling; reports carry the label.
    """
    order, labels = {}, {}
    for case in cases:
        index, letters = order.setdefault(case['contact_hash'], len(order)), ''
        while index >= 0:
            letters = chr(97 + index % 26) + letters
            index = index // 26 - 1
        labels[case['case_id']] = 'p_' + letters
    return labels


def _sample(cases, maximum):
    if len(cases) <= maximum:
        return cases
    contacts = defaultdict(list)
    for case in cases:
        contacts[case['contact_hash']].append(case)
    quotas = dict.fromkeys(sorted(contacts), 0)
    remaining = maximum
    while remaining:
        for contact in quotas:
            if quotas[contact] < len(contacts[contact]) and remaining:
                quotas[contact] += 1
                remaining -= 1
    sampled = []
    for contact, count in quotas.items():
        bucket = contacts[contact]
        # Equal contact allocation, then evenly spaced samples within each
        # contact; this is deterministic and retains temporal coverage.
        sampled.extend(bucket[(index * len(bucket)) // count] for index in range(count))
    return sorted(sampled, key=lambda case: (_instant(case['occurred_at']), case['case_id']))


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise BuildSetsError('DUPLICATE_JSON_FIELD')
        result[key] = value
    return result


def _read_input(path):
    try:
        with Path(path).open('r', encoding='utf-8-sig') as stream:
            header = json.loads(next(stream), object_pairs_hook=_unique_object)
            if (not isinstance(header, dict) or set(header) != {'type', 'format', 'version', 'exported_at'}
                    or header['type'] != 'header' or header['format'] != 'soul-import-v1'
                    or type(header['version']) is not int or header['version'] != 1):
                raise BuildSetsError('INVALID_HEADER')
            _instant(header['exported_at'])
            messages = [json.loads(line, object_pairs_hook=_unique_object) for line in stream]
    except (StopIteration, ValueError, UnicodeError):
        raise BuildSetsError('INVALID_JSONL') from None
    except OSError:
        raise BuildSetsError('INPUT_READ_FAILED') from None
    return _normalize(messages)


def _repository_roots():
    try:
        result = subprocess.run(['git', '-C', str(REPOSITORY), 'worktree', 'list', '--porcelain', '-z'],
                                capture_output=True, encoding='utf-8', check=True)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        raise BuildSetsError('WORKTREE_DISCOVERY_FAILED') from None
    roots = [Path(item[9:]).resolve() for item in result.stdout.split('\0') if item.startswith('worktree ')]
    if not roots:
        raise BuildSetsError('WORKTREE_DISCOVERY_FAILED')
    return roots


def _output_path(output_dir):
    target = Path(output_dir).resolve()
    if any(target == root or root in target.parents for root in _repository_roots()):
        raise BuildSetsError('OUTPUT_INSIDE_REPOSITORY')
    if target.exists() or Path(output_dir).is_symlink():
        raise BuildSetsError('OUTPUT_EXISTS')
    if not target.parent.is_dir():
        raise BuildSetsError('OUTPUT_PARENT_MISSING')
    return target


def build_sets(input_path, output_dir):
    """Write dev/test/history/summary into a fresh external directory.

    The latest ceil(15% of qualified cases) form test before sampling. All
    cases at its earliest instant join test, so tied times never cross splits.
    """
    target = _output_path(output_dir)
    messages = _read_input(input_path)
    cases = _cases(messages)
    test_count = math.ceil(len(cases) * 0.15)
    cutoff = _instant(cases[-test_count]['occurred_at']) if test_count else None
    dev_candidates = [case for case in cases if cutoff is not None and _instant(case['occurred_at']) < cutoff]
    test_candidates = [case for case in cases if cutoff is not None and _instant(case['occurred_at']) >= cutoff]
    dev, test = _sample(dev_candidates, 240), _sample(test_candidates, 60)
    summary = {'kind': 'soul_reply_replay_sets', 'source_messages': len(messages),
               'qualified_cases': len(cases), 'dev_candidates': len(dev_candidates),
               'test_candidates': len(test_candidates), 'dev_cases': len(dev), 'test_cases': len(test),
               'dev_contacts': len({case['contact_hash'] for case in dev}),
               'test_contacts': len({case['contact_hash'] for case in test}),
               'test_reference_only': len(test) < 40,
               'test_fraction_requested': 0.15, 'test_starts_at': _time_text(cutoff) if cutoff else None,
               'history_requires_strict_as_of': True}
    try:
        target.mkdir()
        for name, rows in [('dev.jsonl', dev), ('test.jsonl', test), ('history.jsonl', messages)]:
            with (target / name).open('x', encoding='utf-8', newline='\n') as stream:
                for row in rows:
                    stream.write(json.dumps(row, ensure_ascii=False, separators=(',', ':')) + '\n')
        with (target / 'summary.json').open('x', encoding='utf-8', newline='\n') as stream:
            json.dump(summary, stream, ensure_ascii=True, indent=2)
            stream.write('\n')
    except FileExistsError:
        raise BuildSetsError('OUTPUT_EXISTS') from None
    except OSError:
        # Leave partial output for diagnosis; its existing directory prevents
        # a later command from silently replacing any retained source bodies.
        raise BuildSetsError('OUTPUT_WRITE_FAILED') from None
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description='Build local reply replay sets from soul-import-v1 JSONL.')
    parser.add_argument('--input', required=True)
    parser.add_argument('--output-dir', required=True, help='new directory outside every linked worktree')
    args = parser.parse_args(argv)
    try:
        summary = build_sets(args.input, args.output_dir)
    except BuildSetsError as error:
        sys.stderr.write(f'BUILD_SETS_FAILED {error}\n')
        return 1
    except Exception:
        sys.stderr.write('BUILD_SETS_FAILED UNEXPECTED_FAILURE\n')
        return 1
    sys.stdout.write(json.dumps(summary, ensure_ascii=True) + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
