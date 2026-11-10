"""Synthetic DS-009 only; each source is generated under TemporaryDirectory."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import replay_gap_diagnostic as diagnostic

FIXTURE = HERE.parents[1] / 'fixtures' / 'synthetic-qq-v2'
spec = importlib.util.spec_from_file_location('ds009_fixture', FIXTURE / 'make_fixture.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


class ReplayGapTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='soul-ds009-')
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def inputs(self, variant='target'):
        child = self.directory / variant
        child.mkdir()
        return fixture.build(child, variant)

    def run_cli(self, mode, paths, output=None, extra=()):
        db, exported, replay = paths
        output = output or self.directory / (mode + '.jsonl')
        args = [mode, '--export', str(exported), '--replay', str(replay), '--out', str(output)]
        if mode == 'source':
            args += ['--db', str(db), '--group', str(fixture.GROUP), '--self-uin', fixture.SELF,
                     '--start', str(fixture.T0), '--end', str(fixture.T0 + 80), '--partition', 'integer:2']
            if db.parent.name == 'cross_partition':
                args += ['--partition', 'text:2']
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = diagnostic.main(args + list(extra))
        return code, output, stdout.getvalue(), stderr.getvalue()

    def test_existing_export_loses_excluded_rows_and_does_not_follow_quote(self):
        paths = self.inputs('earlier_export')
        rows = [json.loads(line) for line in paths[1].read_text(encoding='utf-8').splitlines()][1:]
        self.assertEqual([r['id'] for r in rows], ['1', '2', '4', '5', '8', '9', '10'])
        sys.path.insert(0, str(HERE.parent / 'soul-eval'))
        import build_sets
        turns = build_sets.merge_turns(rows)
        owner_index = next(i for i, turn in enumerate(turns) if turn['is_owner'])
        self.assertEqual(turns[owner_index - 1]['sender_id'], 'qq:uid:alice')
        self.assertEqual(len(turns[owner_index - 1]['message_ids']), 2)
        self.assertEqual(len(turns[owner_index]['message_ids']), 2)

    def test_replay_metadata_matches_hand_counts_without_opening_sqlite(self):
        paths = self.inputs()
        with patch.object(sqlite3, 'connect', side_effect=AssertionError('unexpected DB')):
            code, out, _, error = self.run_cli('replay', paths)
        self.assertEqual((code, error), (0, ''))
        result = json.loads(out.read_text(encoding='utf-8'))
        expected = json.loads((FIXTURE / 'expected.replay.json').read_text(encoding='utf-8'))
        self.assertEqual(result, expected)
        # The contact is the export's ordinal; no digest of the conversation id is written.
        self.assertEqual(result['contact_id'], 'c_a')
        self.assertIsNone(re.search('[0-9a-f]{64}', out.read_text(encoding='utf-8')))

    def test_each_quote_classification_and_exclusion_matches_hand_counts(self):
        expected = json.loads((FIXTURE / 'expected.source.json').read_text(encoding='utf-8'))
        for variant, want in expected['variants'].items():
            with self.subTest(variant=variant):
                paths = self.inputs(variant)
                before = paths[0].read_bytes()
                code, out, _, error = self.run_cli('source', paths, self.directory / (variant + '.jsonl'))
                self.assertEqual((code, error), (0, ''))
                got = json.loads(out.read_text(encoding='utf-8'))
                self.assertEqual(got, expected['common'] | {'quote_classification': want})
                for sensitive in ('invented', 'qq:group:', 'alice', 'bob', 'owner', '900009', '9004'):
                    self.assertNotIn(sensitive, out.read_text(encoding='utf-8'))
                self.assertEqual(paths[0].read_bytes(), before)

    def test_explicit_window_does_not_roll_with_current_time(self):
        code, out, _, error = self.run_cli('source', self.inputs(),
                                         extra=('--start', str(fixture.T0 + 5), '--end', str(fixture.T0 + 70)))
        self.assertEqual((code, error), (0, ''))
        self.assertEqual(json.loads(out.read_text(encoding='utf-8'))['target_reference_excluded_rows'], 2)

    def test_individual_metadata_conflicts_unknown_and_duplicate_never_bind(self):
        for variant in ('bad_seq', 'bad_host_seq', 'bad_time', 'bad_uid', 'bad_peer', 'bad_author',
                        'duplicate', 'unknown', 'multiple_quotes'):
            with self.subTest(variant=variant):
                code, out, _, error = self.run_cli('source', self.inputs(variant),
                                                  self.directory / (variant + '.jsonl'))
                self.assertEqual((code, error), (0, ''))
                self.assertEqual(json.loads(out.read_text(encoding='utf-8'))['quote_classification'],
                                 {'position_target': 0, 'c12_other': 0, 'earlier_export': 0,
                                  'excluded_row': 0, 'unresolved': 1, 'no_quote': 1})

    def test_same_seq_in_another_group_does_not_establish_or_break_binding(self):
        code, out, _, error = self.run_cli('source', self.inputs('foreign_group_same_seq'))
        self.assertEqual((code, error), (0, ''))
        self.assertEqual(json.loads(out.read_text(encoding='utf-8'))['quote_classification']['position_target'], 1)

    def test_connection_entry_requires_readonly_and_preserves_callers_transaction(self):
        db_path, exported, replay = self.inputs()
        db = sqlite3.connect(db_path.as_uri() + '?mode=ro', uri=True, isolation_level=None)
        self.addCleanup(db.close)
        kwargs = dict(group=fixture.GROUP, self_uin=fixture.SELF, start=fixture.T0,
                      end=fixture.T0 + 80, partitions=(2,))
        with self.assertRaisesRegex(diagnostic.DiagnosticError, '^DB_CONNECTION_NOT_READ_ONLY$'):
            diagnostic.diagnose_connection(db, exported, replay, **kwargs)
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        result = diagnostic.diagnose_connection(db, exported, replay, **kwargs)
        self.assertTrue(db.in_transaction)
        self.assertEqual(result[0]['c12_excluded_rows'], 1)
        db.execute('ROLLBACK')

    def test_anonymous_mapping_uses_whole_export_before_selecting_group(self):
        paths = self.inputs()
        lines = [json.loads(line) for line in paths[1].read_text(encoding='utf-8').splitlines()]
        lines.append({'type': 'message', 'id': '1', 'occurred_at': '2025-10-24T09:59:00Z',
                      'conversation_id': 'qq:c2c:synthetic', 'sender_scope': 'third_party',
                      'sender_id': 'qq:uid:unrelated', 'text': 'invented unrelated'})
        paths[1].write_text(''.join(json.dumps(row) + '\n' for row in lines), encoding='utf-8')
        replay = json.loads(paths[2].read_text(encoding='utf-8'))
        replay['contact_id'] = 'c_b'
        for turn in replay['context']:
            turn['message_ids'] = ['m_' + chr(ord(ident[2:]) + 1) for ident in turn['message_ids']]
        replay['reference_ids'] = ['m_f', 'm_g']
        paths[2].write_text(json.dumps(replay) + '\n', encoding='utf-8')
        code, out, _, error = self.run_cli('source', paths)
        self.assertEqual((code, error), (0, ''))
        self.assertEqual(json.loads(out.read_text(encoding='utf-8'))['quote_classification']['position_target'], 1)

    def test_output_refuses_repository_and_existing_files(self):
        paths = self.inputs()
        repository_out = FIXTURE / 'must-not-write.jsonl'
        code, _, stdout, stderr = self.run_cli('replay', paths, repository_out)
        self.assertEqual(code, 1)
        self.assertEqual(stdout, '')
        self.assertIn('OUTPUT_LOCATION_REFUSED', stderr)
        self.assertFalse(repository_out.exists())
        out = self.directory / 'keep.jsonl'
        out.write_text('keep', encoding='utf-8')
        code, _, _, _ = self.run_cli('replay', paths, out)
        self.assertEqual(code, 1)
        self.assertEqual(out.read_text(encoding='utf-8'), 'keep')

    def test_errors_do_not_echo_input_and_encrypted_source_is_explicitly_unsupported(self):
        paths = self.inputs()
        paths[0].write_bytes(b'not a readable sqlite database secret')
        code, out, stdout, stderr = self.run_cli('source', paths)
        self.assertEqual((code, stdout, stderr), (1, '', 'DIAGNOSTIC_FAILED SOURCE_NOT_READABLE\n'))
        self.assertFalse(out.exists())
        code, _, stdout, stderr = self.run_cli('replay', paths, extra=('--unknown-secret', 'private-value'))
        self.assertEqual((code, stdout, stderr), (1, '', 'DIAGNOSTIC_FAILED ARGUMENTS_INVALID\n'))

    def test_safe_loading_never_imports_legacy_adapter_or_network(self):
        code = ('import sys; from pathlib import Path; '
                'sys.path.insert(0, ' + repr(str(HERE)) + '); '
                'def_placeholder = None\n'
                'def audit(event, args):\n'
                ' if event == "open" and isinstance(args[0], (str, bytes)) and '
                '"SoulFeedback" in str(args[0]): raise AssertionError("external read")\n'
                ' if event.startswith("socket."): raise AssertionError("network")\n'
                'sys.addaudithook(audit)\n'
                'import replay_gap_diagnostic as d\n'
                'd.load_source_functions()\n'
                'assert "snapshot_source" not in sys.modules\n'
                'assert "online_source" not in sys.modules\n')
        result = subprocess.run([sys.executable, '-B', '-c', code], capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, '', ''))

    def test_ast_loader_ignores_top_level_effects_and_refuses_missing_or_nonliteral_bindings(self):
        source = self.directory / 'adapter.py'
        marker = self.directory / 'must-not-exist'
        source.write_text('open(' + repr(str(marker)) + ', "w").write("effect")\n'
                          'import snapshot_source\nVALUE = (1, 2)\ndef selected(value=None):\n return VALUE\n',
                          encoding='utf-8')
        with patch.object(diagnostic, 'HERE', self.directory):
            loaded = diagnostic._load_selected('adapter.py', {'selected'}, {'VALUE'}, {})
            self.assertEqual(loaded['selected'](), (1, 2))
            self.assertFalse(marker.exists())
            with self.assertRaisesRegex(diagnostic.DiagnosticError, '^SOURCE_ADAPTER_CHANGED$'):
                diagnostic._load_selected('adapter.py', {'missing'}, set(), {})
            source.write_text('VALUE = open(' + repr(str(marker)) + ', "w")\n', encoding='utf-8')
            with self.assertRaisesRegex(diagnostic.DiagnosticError, '^SOURCE_ADAPTER_CHANGED$'):
                diagnostic._load_selected('adapter.py', set(), {'VALUE'}, {})
            self.assertFalse(marker.exists())

    def test_source_window_missing_case_rows_and_changed_identity_stop_without_output(self):
        paths = self.inputs()
        code, out, stdout, stderr = self.run_cli('source', paths,
                                                extra=('--start', str(fixture.T0 + 35)))
        self.assertEqual((code, stdout, stderr), (1, '', 'DIAGNOSTIC_FAILED SOURCE_CASE_CHANGED\n'))
        self.assertFalse(out.exists())
        db = sqlite3.connect(paths[0])
        try:
            db.execute('UPDATE group_msg_table SET [40020]=? WHERE [40001]=4', ('changed',))
            db.commit()
        finally:
            db.close()
        code, out, stdout, stderr = self.run_cli('source', paths)
        self.assertEqual((code, stdout, stderr), (1, '', 'DIAGNOSTIC_FAILED SOURCE_CASE_CHANGED\n'))
        self.assertFalse(out.exists())

    def test_quote_after_reference_start_is_not_earlier_export(self):
        code, out, _, error = self.run_cli('source', self.inputs('future_reference_quote'))
        self.assertEqual((code, error), (0, ''))
        self.assertEqual(json.loads(out.read_text(encoding='utf-8'))['quote_classification'],
                         {'position_target': 1, 'c12_other': 0, 'earlier_export': 0,
                          'excluded_row': 0, 'unresolved': 1, 'no_quote': 0})

    def test_bound_source_candidate_must_match_old_export_time_sender_and_scope(self):
        for changed in ('time', 'uid', 'scope'):
            with self.subTest(changed=changed):
                directory = self.directory / changed
                directory.mkdir()
                paths = fixture.build(directory, 'earlier_export')
                db = sqlite3.connect(paths[0])
                try:
                    column, value = {'time': ('40050', fixture.T0 + 1),
                                     'uid': ('40020', 'changed'), 'scope': ('40033', int(fixture.SELF))}[changed]
                    db.execute('UPDATE group_msg_table SET [' + column + ']=? WHERE [40001]=1', (value,))
                    candidate = db.execute('SELECT * FROM group_msg_table WHERE [40001]=1').fetchone()
                    db.execute('UPDATE group_msg_table SET [40800]=? WHERE [40001]=8',
                               (fixture.quote(candidate) + fixture.text('invented reference a'),))
                    db.commit()
                finally:
                    db.close()
                code, out, _, error = self.run_cli('source', paths, self.directory / (changed + '.jsonl'))
                self.assertEqual((code, error), (0, ''))
                self.assertEqual(json.loads(out.read_text(encoding='utf-8'))['quote_classification'],
                                 {'position_target': 0, 'c12_other': 0, 'earlier_export': 0,
                                  'excluded_row': 0, 'unresolved': 1, 'no_quote': 1})

    def test_explicit_original_partition_excludes_other_partition_null_rows(self):
        code, out, _, error = self.run_cli('source', self.inputs('other_partition'))
        self.assertEqual((code, error), (0, ''))
        result = json.loads(out.read_text(encoding='utf-8'))
        self.assertEqual(result['c12_excluded_rows'], 1)
        self.assertEqual(result['c12_excluded_by_reason'], {'null_body': 1})

    def test_partition_filter_is_applied_to_actual_selector(self):
        db_path, exported, replay = self.inputs('other_partition')
        rows, cases = diagnostic.metadata(exported, replay)
        db = sqlite3.connect(db_path.as_uri() + '?mode=ro', uri=True, isolation_level=None)
        self.addCleanup(db.close)
        db.execute('PRAGMA query_only=ON')
        args = diagnostic.SimpleNamespace(group=fixture.GROUP, self_uin=fixture.SELF,
                                          start=fixture.T0, end=fixture.T0 + 80, partitions=(2,))
        self.assertEqual(diagnostic.source_counts(db, rows, cases, args)[0]['c12_excluded_rows'], 1)

    def test_sqlite_affinity_cannot_broaden_typed_partition(self):
        code, out, stdout, stderr = self.run_cli('source', self.inputs('affinity_text'))
        self.assertEqual((code, stdout, stderr), (1, '', 'DIAGNOSTIC_FAILED SOURCE_CASE_CHANGED\n'))
        self.assertFalse(out.exists())

    def test_affinity_foreign_partition_payload_is_never_returned_or_decoded(self):
        db_path, exported, replay = self.inputs('affinity_text')
        rows, cases = diagnostic.metadata(exported, replay)
        db = sqlite3.connect(db_path.as_uri() + '?mode=ro', uri=True, isolation_level=None)
        self.addCleanup(db.close)
        returned_payloads, decoded_rows = [], []
        def observe_rows(cursor, row):
            if len(row) == 14:
                returned_payloads.append(row[10])
            return row
        db.row_factory = observe_rows
        db.execute('PRAGMA query_only=ON')
        original = diagnostic.mapped_record
        def observe_decode(row, self_uin):
            decoded_rows.append(row[0])
            return original(row, self_uin)
        args = diagnostic.SimpleNamespace(group=fixture.GROUP, self_uin=fixture.SELF,
                                          start=fixture.T0, end=fixture.T0 + 80, partitions=(2,))
        with patch.object(diagnostic, 'mapped_record', side_effect=observe_decode):
            with self.assertRaises(diagnostic.DiagnosticError):
                diagnostic.source_counts(db, rows, cases, args)
        self.assertEqual(returned_payloads, [])
        self.assertEqual(decoded_rows, [])

    def test_scoped_selector_point_query_cannot_read_foreign_partition_or_group(self):
        db_path, _, _ = self.inputs('affinity_text')
        db = sqlite3.connect(db_path.as_uri() + '?mode=ro', uri=True, isolation_level=None)
        self.addCleanup(db.close)
        db.execute('PRAGMA query_only=ON')
        returned_payloads = []
        def observe_rows(cursor, row):
            if len(row) == 14:
                returned_payloads.append(row[10])
            return row
        db.row_factory = observe_rows
        scoped = diagnostic.ScopedSelector(db, group=fixture.GROUP, partitions=(2,),
                                           start=fixture.T0, end=fixture.T0 + 80)
        adapter = diagnostic.load_source_functions()
        self.assertEqual(adapter.select(scoped, fixture.GROUP, 0, 0, identities=[4]), [])
        self.assertEqual(returned_payloads, [])
        with self.assertRaisesRegex(diagnostic.DiagnosticError, '^SOURCE_QUERY_REFUSED$'):
            adapter.select(scoped, fixture.GROUP + 1, 0, 0, identities=[4])
        for query in ('SELECT [40800] FROM group_msg_table', 'PRAGMA query_only=OFF',
                      'SELECT [40001] FROM group_msg_table WHERE [40001]=?'):
            with self.subTest(query=query):
                with self.assertRaisesRegex(diagnostic.DiagnosticError, '^SOURCE_QUERY_REFUSED$'):
                    scoped.execute(query, (4,))

    def test_quote_point_query_never_returns_or_decodes_payload_before_original_window(self):
        db_path, exported, replay = self.inputs('before_window')
        rows, cases = diagnostic.metadata(exported, replay)
        db = sqlite3.connect(db_path.as_uri() + '?mode=ro', uri=True, isolation_level=None)
        self.addCleanup(db.close)
        before_window_rows, decoded_before_window = [], []
        def observe_rows(cursor, row):
            if len(row) == 14 and row[7] < fixture.T0:
                before_window_rows.append(row[0])
            return row
        db.row_factory = observe_rows
        db.execute('PRAGMA query_only=ON')
        original = diagnostic.mapped_record
        def observe_decode(row, self_uin):
            if row[7] < fixture.T0:
                decoded_before_window.append(row[0])
            return original(row, self_uin)
        args = diagnostic.SimpleNamespace(group=fixture.GROUP, self_uin=fixture.SELF,
                                          start=fixture.T0, end=fixture.T0 + 80, partitions=(2,))
        with patch.object(diagnostic, 'mapped_record', side_effect=observe_decode):
            result = diagnostic.source_counts(db, rows, cases, args)
        self.assertEqual(before_window_rows, [])
        self.assertEqual(decoded_before_window, [])
        self.assertEqual(result[0]['quote_classification'],
                         {'position_target': 0, 'c12_other': 0, 'earlier_export': 0,
                          'excluded_row': 0, 'unresolved': 1, 'no_quote': 1})

    def test_partitions_are_required_bounded_and_duplicate_unknown_types_refused(self):
        paths = self.inputs()
        for token in ('integer:2', 'text:', 'real:2', 'integer:9223372036854775808'):
            with self.subTest(token=token):
                code, out, stdout, stderr = self.run_cli('source', paths, extra=('--partition', token))
                self.assertEqual((code, stdout, stderr), (1, '', 'DIAGNOSTIC_FAILED PARTITIONS_INVALID\n'))
                self.assertFalse(out.exists())
        db, exported, replay = paths
        with contextlib.redirect_stderr(io.StringIO()):
            code = diagnostic.main(['source', '--db', str(db), '--export', str(exported),
                                    '--replay', str(replay), '--out', str(self.directory / 'missing.jsonl'),
                                    '--group', str(fixture.GROUP), '--self-uin', fixture.SELF,
                                    '--start', str(fixture.T0), '--end', str(fixture.T0 + 80)])
        self.assertEqual(code, 1)

    def test_case_id_length_and_zero_are_refused_without_echo(self):
        paths = self.inputs()
        original = json.loads(paths[2].read_text(encoding='utf-8'))
        for ident in ('reply-' + '9' * 10000, 'reply-0'):
            paths[2].write_text(json.dumps(original | {'case_id': ident}) + '\n', encoding='utf-8')
            code, out, stdout, stderr = self.run_cli('replay', paths)
            self.assertEqual((code, stdout, stderr), (1, '', 'DIAGNOSTIC_FAILED CASE_MAPPING_INVALID\n'))
            self.assertFalse(out.exists())
if __name__ == '__main__':
    unittest.main()
