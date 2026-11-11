"""Draft the --identifiers table from one history.jsonl the author names.

Run by the author on a source already approved for the voice line. Only that file is
read and nothing leaves the machine. Accounts are the front part of addresses the
redactor does not replace whole, then the speakers, then the conversations. Names
are only guessed from mentions, so the author completes the table against the review
list, whose head says what the guess leaves out. The screen gets counts; the rest
goes to two new files outside the repository.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys
import unicodedata

sys.dont_write_bytecode = True
from build_sets import BuildSetsError, _output_path, _unique_object
from run import validate_identifiers

LIMIT = 512
NAME_LENGTH = 64
SIGN = re.compile('[@＠]')
# A mention typed by hand has no space after it, so sentence punctuation ends the name as well.
ENDS_A_NAME = frozenset('@＠,，。、:：;；!！?？…()（）[]【】<>《》"“”\'‘’「」『』~～/\\|')
# A nickname may open with one of these ("【组长】合成甲"); then only a space or the next mention ends it.
OPENS_A_NAME = frozenset('(（[【<《"“\'‘「『~～')
GROUP_WIDE = '全体成员'
# The redactor's own shapes (soul-policy redactor.rs): an address is replaced whole only when
# its domain has a dot; without one only "@domain" is, and what stands before the @ goes out.
# It does not know the full-width sign, so of an address written with it nothing is replaced.
ADDRESS = re.compile(r'([0-9A-Za-z._%+\-]+)([@＠])([0-9A-Za-z.\-]+)')
CODES = ('INVALID_ARGUMENTS', 'INVALID_HISTORY', 'OUTPUT_INSIDE_REPOSITORY', 'OUTPUT_EXISTS', 'OUTPUT_PARENT_MISSING',
         'OUTPUT_WRITE_FAILED', 'WORKTREE_DISCOVERY_FAILED')


def _rows(path):
    """(sender, conversation, text) of each message, one at a time; blank lines are passed over."""
    try:
        with Path(path).open(encoding='utf-8-sig') as stream:
            for line in stream:
                if not line.strip():
                    continue
                row = json.loads(line, object_pairs_hook=_unique_object)
                if (not isinstance(row, dict)
                        or any(not isinstance(row.get(key), str) for key in ('sender_id', 'conversation_id', 'text'))
                        or not row['sender_id'] or not row['conversation_id']):
                    raise ValueError
                yield row['sender_id'], row['conversation_id'], row['text']
    except (OSError, UnicodeError, ValueError, BuildSetsError):
        raise ValueError('INVALID_HISTORY') from None


def _usable(entry):
    try:
        validate_identifiers({'names': [entry], 'accounts': []})
    except ValueError:
        return False
    return True


def _name(text, start):
    """(candidate, cut) for what follows the mention sign at start - 1.

    The candidate is None when no name follows. cut says that a character the table cannot
    hold, a zero-width one for instance, ended it: the rest of that nickname is in no entry.
    """
    ends = '@＠' if text[start:start + 1] in OPENS_A_NAME else ENDS_A_NAME
    end = start
    while (end < len(text) and end - start < NAME_LENGTH and text[end] not in ends
           and not text[end].isspace() and text[end].isprintable()):
        end += 1
    cut = end < len(text) and not text[end].isspace() and not text[end].isprintable()
    raw = text[start:end]
    # "@Tom." registered as "Tom." would leave every bare "Tom" as it is; the shorter entry covers both.
    bare = raw
    while bare and not bare[-1].isalnum():
        bare = bare[:-1]
    # Signs alone are a name only as pictures ("@🌙"); punctuation as an entry would blank that sign everywhere.
    pictures = any(unicodedata.category(char) == 'So' for char in raw)
    return bare or (raw if pictures else None), cut


def _scan(text, mentions, fronts):
    """Count the name candidates and the address fronts of one message; return how many candidates were cut."""
    whole, cuts = set(), 0
    for match in ADDRESS.finditer(text):
        # A sentence can end right after an address; the redactor drops such trailing signs before it looks for the dot.
        if match.group(2) == '@' and '.' in match.group(3).rstrip('.-'):
            whole.add(match.start(2))
        elif any(char.isalnum() for char in match.group(1)):
            fronts[match.group(1)] += 1
    for match in SIGN.finditer(text):
        if match.start() in whole:
            continue
        name, cut = _name(text, match.end())
        cuts += cut
        if name and name != GROUP_WIDE:
            mentions[name] += 1
    return cuts


def _ranked(counter):
    # Most frequent first; Counter keeps first appearance, and sorted() is stable.
    return sorted(counter.items(), key=lambda item: -item[1])


def _write_new(path, text, created):
    # With a byte order mark, so Windows editors and PowerShell 5.1 read it as UTF-8.
    with path.open('x', encoding='utf-8-sig', newline='\n') as stream:
        created.append(path)
        stream.write(text)


def draft(history, output, review):
    """Write the draft table and its review list; return the counts for the screen."""
    table_path, review_path = _output_path(output), _output_path(review)
    speakers, conversations, mentions, fronts = Counter(), Counter(), Counter(), Counter()
    texts, cuts = [], 0
    for sender, conversation, text in _rows(history):
        text = unicodedata.normalize('NFC', text)
        speakers[sender] += 1
        conversations[conversation] += 1
        cuts += _scan(text, mentions, fronts)
        texts.append(text)
    if not texts:
        raise ValueError('INVALID_HISTORY')
    messages, everything = len(texts), '\n'.join(texts)
    del texts

    def elsewhere(entry, count):
        return max(0, everything.count(entry) - count)

    # What is known to stand in a body comes first, so that it is the last to fall out at the limit.
    groups = [('没有点的地址里 @ 前面的部分', '出现次数', _ranked(fronts)), ('发言人', '消息数', _ranked(speakers)),
              ('会话', '消息数', _ranked(conversations))]
    accounts, seen, unusable, kept, left = [], set(), 0, [], []
    for title, column, entries in groups:
        inside, outside = [], []
        for entry, count in entries:
            if entry in seen:
                continue
            seen.add(entry)
            if not _usable(entry):
                unusable += 1
            elif len(accounts) < LIMIT:
                accounts.append(entry)
                inside.append((entry, count))
            else:
                outside.append((entry, count))
        kept.append((title, column, inside))
        left.append((title, column, outside))
    # Only what the table really holds as an account needs no name entry.
    covered = set(accounts)
    candidates = [(name, count) for name, count in _ranked(mentions) if name not in covered]
    names = [name for name, _ in candidates[:LIMIT]]
    table = validate_identifiers({'names': names, 'accounts': accounts})
    summary = {'kind': 'identifiers_draft', 'messages': messages, 'speakers': len(speakers),
               'conversations': len(conversations), 'addresses_without_dot': sum(fronts.values()),
               'accounts_written': len(accounts), 'accounts_over_limit': sum(len(entries) for _, _, entries in left),
               'accounts_unusable': unusable, 'name_candidates': len(candidates), 'names_written': len(names),
               'names_over_limit': len(candidates) - len(names), 'mentions_cut_at_hidden_character': cuts}
    lines = ['# 标识表草稿的核对清单：只放在本机。表里的每一项在外发前都会被换成占位；多写只是多遮，漏写才会外发。',
             f"# 账号写入 {summary['accounts_written']} 项，超出 {LIMIT} 项上限未写入 {summary['accounts_over_limit']} 项，"
             f"格式不合未写入 {summary['accounts_unusable']} 项；名字候选 {summary['name_candidates']} 个，"
             f"写入 {summary['names_written']} 项，超出上限未写入 {summary['names_over_limit']} 项。",
             '# 名字只是从正文的 @ 提及里猜的，下面几种要自己改草稿表的 names：',
             '#   没被 @ 过的名字（真名、外号、备注名、自己的名字）不在里面，要补；',
             '#   @ 后面没空格时，候选会连着后面的几个字一起截下来，要改回真正的名字；',
             '#   名字里带空格或标点的只截到第一段（“@Syn Thetic”只得到 Syn，“@合成/甲”只得到 合成），后半段要补；',
             '#   以括号、引号、波浪号开头的昵称从符号起一直截到空白（“@【组长】合成甲”整段是一项），名字单独出现的写法要另补；',
             '#   只由标点组成的昵称（“@^_^”“@。。。”）不出候选，也不计数，要遮就自己补；',
             f'#   有 {cuts} 处提及在零宽等看不见的字符处被截断（本机 Python 还不认识的新表情也算在内），'
             '表里放不下这类字符，这些昵称要把看得见的各段分别补进去。',
             '# “别处出现”多的短词（常用词、单个字母，比如表情 T@T 带出来的 T）会把正文里同样的字全遮掉，不是名字或账号就删掉。',
             '# 要改的是草稿表，这份清单只供对照。']
    for position, (title, column, entries) in enumerate(kept):
        if position == 0:
            lines.append(f'[账号：{title}]\t{column}\t别处出现次数')
            lines.extend(f'{entry}\t{count}\t{elsewhere(entry, count)}' for entry, count in entries)
        else:
            lines.append(f'[账号：{title}]\t{column}')
            lines.extend(f'{entry}\t{count}' for entry, count in entries)
    lines.append('[名字候选]\t被 @ 次数\t别处出现次数')
    lines.extend(f'{name}\t{count}\t{elsewhere(name, count)}' for name, count in candidates[:LIMIT])
    for title, column, entries in left:
        if entries:
            lines.append(f'[未写入，超出上限的账号：{title}]\t{column}')
            lines.extend(f'{entry}\t{count}' for entry, count in entries)
    if candidates[LIMIT:]:
        lines.append('[未写入，超出上限的名字候选]\t被 @ 次数')
        lines.extend(f'{name}\t{count}' for name, count in candidates[LIMIT:])
    created = []
    try:
        _write_new(table_path, json.dumps(table, ensure_ascii=False, indent=2) + '\n', created)
        _write_new(review_path, '\n'.join(lines) + '\n', created)
    except BaseException as error:
        # Half a result would make the next run refuse, whatever stopped this one (an interrupt as well);
        # only what this run created is taken back.
        for path in created:
            try:
                path.unlink()
            except OSError:
                pass
        if isinstance(error, OSError):
            raise BuildSetsError('OUTPUT_EXISTS' if isinstance(error, FileExistsError) else 'OUTPUT_WRITE_FAILED') from None
        raise
    return summary


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse would repeat the offending argument, which may be half of a private path.
        raise ValueError('INVALID_ARGUMENTS')


def main(argv=None):
    parser = _Parser(description='Draft the --identifiers table from one history.jsonl; local only.')
    parser.add_argument('--history', required=True, help='the history.jsonl of an approved reply set')
    parser.add_argument('--output', required=True, help='new JSON file outside every linked worktree')
    parser.add_argument('--review', required=True, help='new text file outside every linked worktree')
    try:
        args = parser.parse_args(argv)
        summary = draft(args.history, args.output, args.review)
    except (BuildSetsError, ValueError) as error:
        code = str(error)
        sys.stderr.write(f"IDENTIFIERS_DRAFT_FAILED {code if code in CODES else 'UNEXPECTED_FAILURE'}\n")
        return 1
    except Exception:
        sys.stderr.write('IDENTIFIERS_DRAFT_FAILED UNEXPECTED_FAILURE\n')
        return 1
    sys.stdout.write(json.dumps(summary, ensure_ascii=True) + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
