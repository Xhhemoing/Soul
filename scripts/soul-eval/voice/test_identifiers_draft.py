"""Synthetic checks for the --identifiers draft: one given file is read on this machine, the screen gets counts."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import identifiers_draft
import run


def message(number, sender, text, conversation='g1', scope='third_party'):
    return {'type': 'message', 'id': str(number), 'occurred_at': f'2026-01-01T00:{number // 60 % 60:02d}:{number % 60:02d}Z',
            'sender_scope': scope, 'conversation_id': conversation, 'sender_id': sender, 'text': text}


class DraftTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.history, self.output, self.review = (self.root / name for name in (
            'history.jsonl', 'identifiers.json', 'identifiers-review.txt'))

    def write(self, rows):
        self.history.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows), encoding='utf-8')

    def draft(self, *extra):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = identifiers_draft.main(['--history', str(self.history), '--output', str(self.output),
                                           '--review', str(self.review), *extra])
        return code, stdout.getvalue(), stderr.getvalue()

    def table(self):
        return json.loads(self.output.read_text(encoding='utf-8-sig'))

    def listed(self):
        return self.review.read_text(encoding='utf-8-sig')

    def names(self, *texts):
        self.write([message(number, 'uid-1', text) for number, text in enumerate(texts, 1)])
        code, stdout, _ = self.draft()
        self.assertEqual(0, code)
        self.summary = json.loads(stdout)
        # Whatever was guessed, the runner takes the draft as it is.
        self.assertEqual(self.table(), run.load_identifiers(self.output))
        return self.table()['names']

    def test_speakers_and_conversations_become_accounts_and_mentions_become_name_candidates(self):
        self.write([message(1, 'uid-100', '@合成乙 好的', conversation='g2', scope='self'),
                    message(2, 'uid-200', '合成问题 @合成甲 在吗'),
                    message(3, 'uid-200', '合成甲说过了，@合成甲 也在'),
                    message(4, 'uid-200', '问一下@合成丙，行吗'),
                    message(5, 'uid-300', '合成回复', conversation='g2')])
        code, stdout, stderr = self.draft()
        self.assertEqual((0, ''), (code, stderr))
        # Each group with the most frequent first and the rest as they first appear: speakers, then conversations.
        self.assertEqual({'accounts': ['uid-200', 'uid-100', 'uid-300', 'g1', 'g2'],
                          'names': ['合成甲', '合成乙', '合成丙']}, self.table())
        # The runner takes the draft as it is; the mark lets Windows editors and PowerShell 5.1 read both as UTF-8.
        self.assertEqual(self.table(), run.load_identifiers(self.output))
        self.assertEqual([b'\xef\xbb\xbf'] * 2, [path.read_bytes()[:3] for path in (self.output, self.review)])
        self.assertEqual({'kind': 'identifiers_draft', 'messages': 5, 'speakers': 3, 'conversations': 2,
                          'addresses_without_dot': 0, 'accounts_written': 5, 'accounts_over_limit': 0,
                          'accounts_unusable': 0, 'name_candidates': 3, 'names_written': 3, 'names_over_limit': 0,
                          'mentions_cut_at_hidden_character': 0}, json.loads(stdout))
        # The review list says how often each candidate was mentioned and how often it stands without the @.
        self.assertIn('\n合成甲\t2\t1\n', self.listed())
        self.assertIn('\n合成乙\t1\t0\n', self.listed())
        self.assertIn('\nuid-200\t3\n', self.listed())
        self.assertIn('\ng1\t3\n', self.listed())

    def test_the_review_list_opens_with_what_the_guess_leaves_out(self):
        self.assertEqual(['合成甲'], self.names('@合成甲 好'))
        head = [line for line in self.listed().splitlines() if line.startswith('#')]
        for said in ('没被 @ 过的名字', '没空格', '带空格或标点', '以括号、引号、波浪号开头', '只由标点组成', '看不见的字符',
                     '还不认识的新表情', '单个字母', '要改的是草稿表'):
            self.assertEqual(1, sum(said in line for line in head), said)

    def test_the_screen_shows_counts_only_and_the_files_hold_no_body_beyond_what_follows_a_mention(self):
        self.write([message(1, 'uid-200', '合成正文 @合成甲 在吗 someone@localhost'),
                    message(2, 'uid-100', '合成回复', scope='self')])
        code, stdout, stderr = self.draft()
        self.assertEqual((0, ''), (code, stderr))
        self.assertTrue(stdout.isascii())
        for private in ('uid-200', 'uid-100', 'g1', 'someone', 'localhost', str(self.root), self.root.name):
            self.assertNotIn(private, stdout)
        for path in (self.output, self.review):
            text = path.read_text(encoding='utf-8-sig')
            for body in ('合成正文', '在吗', '合成回复'):
                self.assertNotIn(body, text)

    def test_a_mention_ends_at_space_or_punctuation(self):
        self.assertEqual(['合成甲', '合成乙', '合成丙', '合成丁'],
                         self.names('@合成甲，你好 @合成乙:在吗 （@合成丙）', '@合成丁'))

    def test_the_full_width_sign_is_a_mention_too(self):
        self.assertEqual(['合成甲'], self.names('＠合成甲 好', '合成甲在'))
        self.assertIn('\n合成甲\t1\t1\n', self.listed())

    def test_the_next_mention_ends_a_name_whichever_sign_it_is_written_with(self):
        self.assertEqual(['合成甲', '合成乙', '【组长】合成丙', '合成丁'],
                         self.names('@合成甲＠合成乙 好', '@【组长】合成丙＠合成丁 好'))

    def test_other_uses_are_not_counted_across_two_messages(self):
        self.assertEqual(['合成甲'], self.names('@合成甲 好', '结尾是合成', '甲开头'))
        self.assertIn('\n合成甲\t1\t0\n', self.listed())

    def test_a_mention_with_nothing_after_the_name_takes_the_following_words_along(self):
        # Not a name the author wants: the review list says so, and the count of other uses is 0.
        self.assertEqual(['合成甲你在哪里呀'], self.names('@合成甲你在哪里呀', '合成甲在这'))
        self.assertIn('\n合成甲你在哪里呀\t1\t0\n', self.listed())

    def test_a_name_with_a_space_or_punctuation_gives_its_first_part_only(self):
        # The rest goes out unless the author completes the entry; the head of the review list says so.
        self.assertEqual(['Syn', 'O', '合成', '合甲', '合丙', '合戊', '【管理'],
                         self.names('@Syn Thetic 好', "@O'Synth 好", '@合成 己 好', '@合甲/乙 好', '@合丙~丁 好', '@合戊:己 好',
                                    '@【管理】 合庚 好'))

    def test_a_nickname_that_opens_with_a_bracket_or_a_quote_is_taken_up_to_the_next_space(self):
        self.assertEqual(['【组长】合成甲', '[设计]合成戊', '~合成乙', '“合成丁', '（合成）己'],
                         self.names('@【组长】合成甲 你好', '问@[设计]合成戊 在吗', '@~合成乙~ 在', '@“合成丁” 在',
                                    '@（合成）己@【组长】合成甲 都在'))
        self.assertIn('\n【组长】合成甲\t2\t0\n', self.listed())

    def test_trailing_signs_are_dropped_so_the_bare_name_is_covered_too(self):
        # "@Tom." would otherwise register "Tom." and leave every bare "Tom" as it is.
        self.assertEqual(['Tom', '合成甲', 'Li.Lei', '🌙'], self.names('@Tom. 你好', '@合成甲🌙 在', '@Li.Lei- 好', '@🌙 好'))

    def test_punctuation_after_the_sign_is_no_name(self):
        # One of these as an entry would blank the same sign all through the material.
        self.assertEqual([], self.names('@，然后呢', '到此为止@。', '@) 好', '@_@ 困', '@.@', '@- 好', '@~ 好', '@～～ 好',
                                        '@ @@ 孤零零的符号', '@^_^ 好', '@。。。', '@*** 好', '@=_= 困'))
        self.assertEqual(['uid-1', 'g1'], self.table()['accounts'])

    def test_the_group_wide_mention_and_what_the_accounts_already_cover_are_not_names(self):
        self.assertEqual([], self.names('@全体成员 开会', '@uid-1 是我自己 @g1'))

    def test_a_mention_of_an_account_that_did_not_fit_stays_a_name(self):
        self.write([message(1, 'uid-1', '合成'), message(2, 'uid-1', '合成'), message(3, 'uid-2', '合成 @uid-3 在吗'),
                    message(4, 'uid-3', '合成')])
        with patch.object(identifiers_draft, 'LIMIT', 2):
            code, stdout, _ = self.draft()
        self.assertEqual(0, code)
        self.assertEqual({'accounts': ['uid-1', 'uid-2'], 'names': ['uid-3']}, self.table())
        self.assertEqual((2, 2), tuple(json.loads(stdout)[key] for key in ('accounts_written', 'accounts_over_limit')))

    def test_a_name_is_cut_at_64_characters_and_at_anything_the_table_cannot_hold(self):
        self.assertEqual(['长' * 64, '合成', '合', '合成丁', '合成戊'],
                         self.names('@' + '长' * 65, '@合成\u202e甲', '@合\u200b成乙 好', '@\u200b合成丙',
                                    '@合成丁\u3000好', '@合成戊\n好'))
        # The rest of such a nickname is in no entry; the count tells the author to look for it. A wide space
        # or a line break after a name is no such character.
        self.assertEqual(3, self.summary['mentions_cut_at_hidden_character'])
        self.assertIn('有 3 处', self.listed())

    def test_two_spellings_of_one_name_are_one_candidate_and_wide_letters_stay_wide(self):
        self.assertEqual(['Caf\u00e9', 'Ｓｙｎ'], self.names('@Cafe\u0301 好', '@Caf\u00e9 好', '@Ｓｙｎ 好'))

    def test_a_whole_address_is_not_a_mention_but_one_without_a_dot_gives_its_front_part_as_an_account(self):
        # The redactor replaces a dotted address whole; of name@localhost it replaces only "@localhost".
        self.write([message(1, 'uid-1', '写信到 someone@example.com 或 a.b@mail.example.org。'),
                    message(2, 'uid-1', '内网是 front.part@localhost，还有 front.part@intranet-'),
                    message(3, 'uid-1', '句末的 other@example.com.'),
                    message(4, 'uid-1', '也是句末 last.one@localhost. 另有 odd.one@- 和 ._.@localhost'),
                    # The redactor drops every trailing sign before it looks for the dot, a hyphen as well.
                    message(5, 'uid-1', '还有 tail.one@intra.-')])
        code, stdout, _ = self.draft()
        self.assertEqual(0, code)
        # What is known to stand in a body comes before the speakers and the conversations.
        self.assertEqual({'accounts': ['front.part', 'last.one', 'odd.one', 'tail.one', 'uid-1', 'g1'],
                          'names': ['localhost', 'intranet', 'intra']}, self.table())
        self.assertEqual(5, json.loads(stdout)['addresses_without_dot'])
        self.assertIn('\nfront.part\t2\t0\n', self.listed())
        self.assertEqual(self.table(), run.load_identifiers(self.output))

    def test_an_address_written_with_the_full_width_sign_gives_its_front_part_whatever_the_domain(self):
        # The redactor does not know that sign, so nothing of such an address is replaced, dot or no dot.
        self.write([message(1, 'uid-1', '写信到 front.q＠example.com 或 front.r＠localhost，不是 ._.＠localhost')])
        code, stdout, _ = self.draft()
        self.assertEqual(0, code)
        self.assertEqual({'accounts': ['front.q', 'front.r', 'uid-1', 'g1'], 'names': ['localhost', 'example.com']},
                         self.table())
        self.assertEqual(2, json.loads(stdout)['addresses_without_dot'])
        self.assertEqual(self.table(), run.load_identifiers(self.output))

    def test_a_letter_before_the_sign_in_an_emoticon_is_listed_with_its_other_uses(self):
        self.write([message(1, 'uid-1', 'T@T 合成'), message(2, 'uid-1', 'The Test')])
        self.assertEqual(0, self.draft()[0])
        self.assertEqual({'accounts': ['T', 'uid-1', 'g1'], 'names': []}, self.table())
        self.assertIn('\nT\t1\t3\n', self.listed())

    def test_an_address_front_is_written_even_when_the_speakers_alone_exceed_the_limit(self):
        self.write([message(1, 'uid-1', '合成 front.z@localhost'), message(2, 'uid-2', '合成'), message(3, 'uid-3', '合成')])
        with patch.object(identifiers_draft, 'LIMIT', 2):
            code, stdout, _ = self.draft()
        self.assertEqual(0, code)
        self.assertEqual(['front.z', 'uid-1'], self.table()['accounts'])
        left_out = self.listed()[self.listed().index('[未写入'):]
        self.assertEqual(['uid-2\t1', 'uid-3\t1', 'g1\t3'], [line for line in left_out.splitlines() if '[' not in line])

    def test_a_string_that_is_both_a_speaker_and_a_conversation_is_written_once(self):
        self.write([message(1, 'uid-1', '合成', conversation='uid-1'), message(2, 'uid-2', '合成', conversation='uid-1')])
        code, stdout, _ = self.draft()
        self.assertEqual((0, ['uid-1', 'uid-2'], 2), (code, self.table()['accounts'], json.loads(stdout)['accounts_written']))

    def test_more_than_the_limit_keeps_the_most_frequent_and_says_how_many_were_left_out(self):
        rows, number = [], 0
        for speaker in range(520):
            for _ in range(2 if speaker < 5 else 1):
                number += 1
                rows.append(message(number, f'uid-{speaker:04d}', f'合成 @名{speaker:04d} @名{speaker % 3:04d}'))
        self.write(rows)
        code, stdout, _ = self.draft()
        self.assertEqual(0, code)
        table, summary = self.table(), json.loads(stdout)
        self.assertEqual((512, 512), (len(table['accounts']), len(table['names'])))
        # The five who said the most come first; the conversation and the last speakers did not fit.
        self.assertEqual([f'uid-{speaker:04d}' for speaker in range(5)], table['accounts'][:5])
        self.assertNotIn('g1', table['accounts'])
        self.assertEqual((520, 1, 512, 9, 520, 512, 8), tuple(summary[key] for key in (
            'speakers', 'conversations', 'accounts_written', 'accounts_over_limit', 'name_candidates',
            'names_written', 'names_over_limit')))
        self.assertEqual(['名0000', '名0001', '名0002'], table['names'][:3])
        self.assertEqual(table, run.load_identifiers(self.output))
        # What did not fit is still in the list, apart, so the author can swap it in.
        left_out = self.listed()[self.listed().index('[未写入'):]
        self.assertIn('\ng1\t525\n', left_out)
        self.assertIn('\nuid-0519\t1\n', left_out)
        self.assertNotIn('\nuid-0519\t1\n', self.listed()[:self.listed().index('[未写入')])
        self.assertEqual(8, sum(line.startswith('名') for line in left_out.splitlines()))

    def test_an_entry_the_runner_would_refuse_is_left_out_and_counted(self):
        self.write([message(1, 'u' * 257, '合成'), message(2, 'uid-1', '合成 @合成甲'), message(3, ' uid-2', '合成')])
        code, stdout, _ = self.draft()
        self.assertEqual(0, code)
        self.assertEqual((['uid-1', 'g1'], 2), (self.table()['accounts'], json.loads(stdout)['accounts_unusable']))
        self.assertEqual(self.table(), run.load_identifiers(self.output))
        self.assertNotIn('u' * 257, self.listed())

    def test_blank_lines_and_a_byte_order_mark_in_the_history_are_passed_over(self):
        rows = [json.dumps(message(number, 'uid-1', '合成 @合成甲'), ensure_ascii=False) for number in (1, 2)]
        self.history.write_text('\ufeff' + rows[0] + '\r\n\r\n' + rows[1] + '\n\n \n', encoding='utf-8')
        code, stdout, _ = self.draft()
        self.assertEqual((0, 2, ['合成甲']), (code, json.loads(stdout)['messages'], self.table()['names']))

    def test_a_history_that_cannot_be_read_as_messages_writes_nothing(self):
        for name, text in (('missing', None), ('empty', ''), ('blank lines only', '\n \n'), ('not json', 'not json\n'),
                           ('no sender', json.dumps({'conversation_id': 'g1', 'text': '合成'}) + '\n'),
                           ('text is not text', json.dumps(message(1, 'uid-1', '合成') | {'text': 7}) + '\n'),
                           ('empty sender', json.dumps(message(1, '', '合成')) + '\n'),
                           ('empty conversation', json.dumps(message(1, 'uid-1', '合成', conversation='')) + '\n'),
                           ('a list', json.dumps([message(1, 'uid-1', '合成')]) + '\n'),
                           ('bad second line', json.dumps(message(1, 'uid-1', '合成')) + '\n{"sender_id": 7}\n'),
                           ('duplicate field', '{"sender_id":"a","sender_id":"b","conversation_id":"g","text":"t"}\n'),
                           ('not utf-8', b'\xff\xfe\n')):
            with self.subTest(name):
                self.history.unlink(missing_ok=True)
                if isinstance(text, bytes):
                    self.history.write_bytes(text)
                elif text is not None:
                    self.history.write_text(text, encoding='utf-8')
                self.assertEqual((1, '', 'IDENTIFIERS_DRAFT_FAILED INVALID_HISTORY\n'), self.draft())
                self.assertFalse(self.output.exists() or self.review.exists())

    def test_output_goes_only_to_new_files_outside_the_repository(self):
        self.write([message(1, 'uid-1', '合成 @合成甲')])
        inside = Path(__file__).resolve().parent / 'identifiers-draft-test.json'
        self.addCleanup(inside.unlink, missing_ok=True)
        for name, changes, code in (
                ('inside the repository', {'output': inside}, 'OUTPUT_INSIDE_REPOSITORY'),
                ('review inside the repository', {'review': inside}, 'OUTPUT_INSIDE_REPOSITORY'),
                ('existing table', {'output': self.history}, 'OUTPUT_EXISTS'),
                ('existing review', {'review': self.history}, 'OUTPUT_EXISTS'),
                ('one file for both', {'review': self.output}, 'OUTPUT_EXISTS'),
                ('no such folder', {'output': self.root / 'missing' / 'identifiers.json'}, 'OUTPUT_PARENT_MISSING')):
            with self.subTest(name):
                before = self.output, self.review
                self.output, self.review = changes.get('output', self.output), changes.get('review', self.review)
                try:
                    self.assertEqual((1, '', f'IDENTIFIERS_DRAFT_FAILED {code}\n'), self.draft())
                finally:
                    self.output, self.review = before
                self.assertFalse(inside.exists() or self.output.exists() or self.review.exists())
        # A second run does not replace what the author may already have edited.
        self.assertEqual(0, self.draft()[0])
        edited = self.output.read_bytes()
        self.assertEqual((1, '', 'IDENTIFIERS_DRAFT_FAILED OUTPUT_EXISTS\n'), self.draft())
        self.assertEqual(edited, self.output.read_bytes())

    def test_a_table_whose_review_list_could_not_be_written_is_taken_back(self):
        self.write([message(1, 'uid-1', '合成 @合成甲')])
        opened = Path.open

        class StopsHalfWay:
            """The review list as this run created it, whose first write fails after a few characters."""
            def __init__(self, stream):
                self.stream = stream

            def __enter__(self):
                self.stream.__enter__()
                return self

            def __exit__(self, *args):
                return self.stream.__exit__(*args)

            def write(self, text):
                self.stream.write(text[:3])
                raise OSError('合成正文')

        for name, failure, code in (('disk', OSError('合成正文'), 'OUTPUT_WRITE_FAILED'),
                                    ('appeared meanwhile', FileExistsError('合成正文'), 'OUTPUT_EXISTS'),
                                    ('stops half-way', None, 'OUTPUT_WRITE_FAILED'),
                                    ('unexpected', RuntimeError('合成正文'), 'UNEXPECTED_FAILURE')):
            with self.subTest(name):
                def failing(path, *args, failure=failure, **kwargs):
                    if path.name != self.review.name:
                        return opened(path, *args, **kwargs)
                    if failure is None:
                        return StopsHalfWay(opened(path, *args, **kwargs))
                    if isinstance(failure, FileExistsError):
                        # Someone put a file there after the check. It is theirs, not this run's.
                        with opened(path, 'w', encoding='utf-8') as stream:
                            stream.write('别人的清单')
                    raise failure
                with patch.object(Path, 'open', failing):
                    self.assertEqual((1, '', f'IDENTIFIERS_DRAFT_FAILED {code}\n'), self.draft())
                # Only what this run created is taken back, so the same command can simply be run again.
                self.assertFalse(self.output.exists())
                if isinstance(failure, FileExistsError):
                    self.assertEqual('别人的清单', self.review.read_text(encoding='utf-8'))
                    self.review.unlink()
                self.assertFalse(self.review.exists())
        self.assertEqual(0, self.draft()[0])

    def test_a_wrong_command_line_is_refused_without_repeating_it(self):
        self.write([message(1, 'uid-1', '合成 @合成甲')])
        self.assertEqual((1, '', 'IDENTIFIERS_DRAFT_FAILED INVALID_ARGUMENTS\n'), self.draft('private half of a path'))
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = identifiers_draft.main(['--history', str(self.history), '--unknown', 'uid-1'])
        self.assertEqual((1, '', 'IDENTIFIERS_DRAFT_FAILED INVALID_ARGUMENTS\n'), (code, stdout.getvalue(), stderr.getvalue()))
        self.assertFalse(self.output.exists() or self.review.exists())

    def test_an_unexpected_failure_says_nothing_about_the_data(self):
        self.write([message(1, 'uid-1', '合成 @合成甲')])
        original = identifiers_draft.draft
        self.addCleanup(setattr, identifiers_draft, 'draft', original)
        for error in (RuntimeError('合成正文 uid-1'), ValueError('合成正文 uid-1'), identifiers_draft.BuildSetsError('uid-1')):
            with self.subTest(type(error).__name__):
                def broken(*_, error=error):
                    raise error
                identifiers_draft.draft = broken
                self.assertEqual((1, '', 'IDENTIFIERS_DRAFT_FAILED UNEXPECTED_FAILURE\n'), self.draft())


if __name__ == '__main__':
    unittest.main()
