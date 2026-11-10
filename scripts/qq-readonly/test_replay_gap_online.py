"""M1-4 synthetic adapter tests; never import the private online reader."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import replay_gap_online as entry
import replay_gap_diagnostic as diagnostic

spec = importlib.util.spec_from_file_location('m14_fixture', HERE.parents[1] / 'fixtures/synthetic-qq-v2/make_fixture.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


class AdapterTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='m1-4-r1-', dir='E:/Project/Soul-longrun-logs')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.dbpath, self.export, self.replay = fixture.build(self.root, 'target')
        self.args = SimpleNamespace(group=fixture.GROUP, self_uin=fixture.SELF,
                                    start=fixture.T0, end=fixture.T0 + 80, partitions=(2,))
        self.scope = dict(self_account_id=fixture.SELF, start_epoch_seconds=fixture.T0,
                          end_epoch_seconds=fixture.T0 + 80, work_dir=str(self.root))
        self.events = []
        self.connections = []
        owner = self

        class Reader:
            def __init__(self, key, scope, source, dll):
                self._key, self.api = key, object()
                owner.events.append('create')

            @contextlib.contextmanager
            def connect(self, name):
                owner.events.append(name)
                db = sqlite3.connect(owner.dbpath.as_uri() + '?mode=ro', uri=True, isolation_level=None)
                owner.connections.append(db)
                db.execute('PRAGMA query_only=ON')
                db.set_trace_callback(lambda sql: owner.events.append(sql) if sql in ('BEGIN', 'ROLLBACK') else None)
                try:
                    yield db
                finally:
                    owner.events.append('connection_closed')
                    db.close()

            def close(self):
                owner.events.append('closed')
                self._key = None

        @contextlib.contextmanager
        def suppress():
            yield

        def original(*args):
            self.events.append('original')
            return sqlite3.connect(':memory:')

        legacy = SimpleNamespace(reader=SimpleNamespace(
            inside=lambda path, root: path, open_readonly=original, native_stderr_suppressed=suppress),
            qualification=SimpleNamespace(metadata=SimpleNamespace(resolve_group=lambda db, scope: fixture.GROUP)))
        self.online = SimpleNamespace(load_config=lambda: (self.scope, self.root, self.root / 'fake.dll'),
                                      OnlineReader=Reader, legacy=legacy, ROOT=self.root)

    def run_online(self):
        return entry.online_counts(self.args, self.export, self.replay, 'synthetic-key', online=self.online)

    def test_replay_is_count_only_without_online_import(self):
        out = self.root / 'counts.jsonl'
        stdout = io.StringIO()
        with patch.dict(sys.modules, {'online_source': None}), contextlib.redirect_stdout(stdout):
            code = entry.main(['replay', '--export', str(self.export), '--replay', str(self.replay), '--out', str(out)])
        self.assertEqual(code, 0)
        got = json.loads(out.read_text(encoding='utf-8'))
        expected = json.loads((HERE.parents[1] / 'fixtures/synthetic-qq-v2/expected.replay.json').read_text(encoding='utf-8'))
        del expected['contact_id']
        self.assertEqual(got, expected)
        self.assertEqual(json.loads(stdout.getvalue()), {'status': 'DIAGNOSTIC_OK', 'cases': 1})

    def test_online_reuses_connection_and_rolls_back_before_close(self):
        real = diagnostic.diagnose_connection

        def observe(db, *args, **kwargs):
            self.assertTrue(db.in_transaction)
            result = real(db, *args, **kwargs)
            self.assertTrue(db.in_transaction)
            return result

        with patch.object(diagnostic, 'diagnose_connection', side_effect=observe):
            results = self.run_online()
        self.assertEqual(results[0]['quote_classification']['position_target'], 1)
        self.assertNotIn('contact_id', results[0])
        self.assertNotIn('contact_hash', results[0])
        self.assertEqual(self.events[-2:], ['connection_closed', 'closed'])
        self.assertEqual(self.events[-3], 'ROLLBACK')
        for db in self.connections:
            with self.assertRaises(sqlite3.ProgrammingError):
                db.execute('SELECT 1')

    def test_scope_identity_window_and_partition_fail_before_reader(self):
        for key, value in [('self_uin', '12345'), ('start', fixture.T0 - 1),
                           ('end', fixture.T0 + 81), ('partitions', ()), ('group', 0)]:
            original = getattr(self.args, key)
            with self.subTest(key=key):
                setattr(self.args, key, value)
                with self.assertRaises(diagnostic.DiagnosticError):
                    self.run_online()
                self.assertEqual(self.events, [])
                setattr(self.args, key, original)

    def test_original_or_current_group_drift_closes_without_messages(self):
        resolver = self.online.legacy.qualification.metadata
        for sequence in [(fixture.GROUP + 1,), (fixture.GROUP, fixture.GROUP + 1)]:
            with self.subTest(sequence=sequence), patch.object(resolver, 'resolve_group', side_effect=sequence):
                self.events.clear()
                with self.assertRaisesRegex(diagnostic.DiagnosticError, 'GROUP_MAPPING_CONFLICT'):
                    self.run_online()
                self.assertNotIn('nt_msg.db', self.events)
                self.assertEqual(self.events[-1], 'closed')

    def test_failure_rolls_back_and_closes(self):
        def fail(db, *args, **kwargs):
            self.assertTrue(db.in_transaction)
            raise RuntimeError('secret body path credential')
        with patch.object(diagnostic, 'diagnose_connection', side_effect=fail):
            with self.assertRaises(RuntimeError):
                self.run_online()
        self.assertEqual(self.events[-2:], ['connection_closed', 'closed'])
        self.assertEqual(self.events[-3], 'ROLLBACK')

    def test_wrong_typed_partition_never_fills_missing_cases(self):
        self.args.partitions = ('2',)
        with self.assertRaisesRegex(diagnostic.DiagnosticError, 'SOURCE_CASE_CHANGED'):
            self.run_online()
        self.assertEqual(self.events[-3:], ['ROLLBACK', 'connection_closed', 'closed'])

    def test_ps_consumer_process_lifecycle_and_summary_validation(self):
        child = self.root / 'fake_child.py'
        child.write_text("""import json, sys
frame = json.loads(sys.stdin.readline())
assert frame == {'key': 'synthetic-key'}
mode = sys.argv[sys.argv.index('--group') + 1]
if mode == 'stderr':
    print('secret body credential path', file=sys.stderr)
if mode == 'bad':
    print(json.dumps({'status':'DIAGNOSTIC_OK', 'cases':1, 'body':'secret'}))
elif mode == 'bool':
    print(json.dumps({'status':'DIAGNOSTIC_OK', 'cases':True}))
else:
    print(json.dumps({'status':'DIAGNOSTIC_OK', 'cases':1}))
sys.exit(7 if mode == 'failed' else 0)
""", encoding='utf-8')
        harness = r"""$ErrorActionPreference = 'Stop'
$tokens = $null; $errors = $null
$tree = [System.Management.Automation.Language.Parser]::ParseFile($env:M14_PS, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw 'PARSE_FAILED' }
$assignment = $tree.FindAll({ param($n) $n -is [System.Management.Automation.Language.AssignmentStatementAst] -and $n.Left.Extent.Text -ceq '$consumer' }, $true) | Where-Object { $_.Right.Extent.Text.Contains('[Action[string]]') }
if (@($assignment).Count -ne 1) { throw 'CONSUMER_MISSING' }
$state = @{ Exit = -1; Cases = $null; Cleanup = $true }
$targets = @{ python_path = $env:M14_PY }
$adapterPath = $env:M14_CHILD
$exportPath = 'synthetic-export'; $replayPath = 'synthetic-replay'
$group = $env:M14_MODE; $selfUin = '1'; $windowStart = '1'; $windowEnd = '2'
$partitions = @('integer:2'); $outputPath = 'synthetic-out'
. ([scriptblock]::Create($assignment.Extent.Text))
try { $consumer.Invoke('synthetic-key') } catch { }
$state | ConvertTo-Json -Compress
"""
        import os
        for mode in ('ok', 'failed', 'stderr', 'bad', 'bool'):
            with self.subTest(mode=mode):
                env = dict(os.environ, M14_PS=str(HERE / 'run_replay_gap.ps1'), M14_PY=sys.executable,
                           M14_CHILD=str(child), M14_MODE=mode)
                run = subprocess.run(['pwsh', '-NoProfile', '-Command', harness], capture_output=True,
                                     text=True, encoding='utf-8', env=env, timeout=30)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(run.stderr, '')
                state = json.loads(run.stdout)
                self.assertTrue(state['Cleanup'])
                self.assertEqual(state['Exit'], 7 if mode == 'failed' else 0)
                self.assertEqual(state['Cases'], 1 if mode == 'ok' else None)

    def test_strict_output_allowlist_and_relations(self):
        result = self.run_online()[0]
        for mutation in [dict(result, text='secret'), dict(result, target_turn_rows=True),
                         dict(result, c12_excluded_rows=999), dict(result, case_id='secret'),
                         dict(result, quote_classification={'unknown': 1}),
                         # The ordinal is the only extra field let in; a digest or a source id is refused.
                         dict(result, contact_hash='a' * 64), dict(result, contact_id='a' * 64),
                         dict(result, contact_id='qq:group:900009'), dict(result, contact_id=['c_a'])]:
            with self.subTest(mutation=mutation), self.assertRaises(diagnostic.DiagnosticError):
                entry.sanitize_results([mutation], source=True)

    def test_existing_output_and_fixed_failure(self):
        out = self.root / 'keep.jsonl'
        out.write_text('keep', encoding='utf-8')
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = entry.main(['replay', '--export', str(self.export), '--replay', str(self.replay), '--out', str(out)])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(stdout.getvalue()), {'status': 'DIAGNOSTIC_FAILED'})
        self.assertEqual(stderr.getvalue(), '')
        self.assertEqual(out.read_text(encoding='utf-8'), 'keep')

    def test_python_path_rejection_precedes_all_legacy_probes_and_key(self):
        bad_paths = [r'\\synthetic.invalid\share\out.jsonl', r'\\?\E:\out.jsonl',
                     r'\\.\E:\out.jsonl', r'\??\E:\out.jsonl', 'Q:/out.jsonl',
                     '//synthetic.invalid/share/out.jsonl', 'E:out.jsonl', 'E:/x/../out.jsonl',
                     'E:/x/out.jsonl:stream', 'E:/NUL.jsonl']
        good = ['E:/synthetic/export.jsonl', 'E:/synthetic/replay.jsonl', 'E:/synthetic/out.jsonl']
        for mode in ('replay', 'online'):
            for index in range(3):
                for bad in bad_paths:
                    paths = list(good)
                    paths[index] = bad
                    argv = [mode, '--export', paths[0], '--replay', paths[1], '--out', paths[2]]
                    if mode == 'online':
                        argv += ['--group', '1', '--self-uin', '1', '--start', '1', '--end', '2', '--partition', 'integer:2']
                    with self.subTest(mode=mode, index=index, bad=bad), \
                            patch.object(entry, '_drive_type', side_effect=lambda root: 4 if root.startswith('Q:') else 3, create=True), \
                            patch.object(entry, '_path_attributes', side_effect=AssertionError('unexpected path probe'), create=True) as probe, \
                            patch.object(diagnostic, 'local_path', side_effect=AssertionError('legacy probe')) as legacy, \
                            patch.object(diagnostic, 'metadata') as metadata, patch.object(entry, 'online_counts') as source, \
                            patch.object(sys, 'stdin') as key, contextlib.redirect_stdout(io.StringIO()):
                        self.assertEqual(entry.main(argv), 1)
                        probe.assert_not_called()
                        legacy.assert_not_called()
                        metadata.assert_not_called()
                        source.assert_not_called()
                        key.readline.assert_not_called()

    def test_python_root_first_reparse_check_never_probes_descendant(self):
        seen = []
        def attributes(path):
            seen.append(path)
            return 0x400 if path == 'E:\\synthetic' else 0x10
        with patch.object(entry, '_drive_type', return_value=3, create=True), \
                patch.object(entry, '_path_attributes', side_effect=attributes, create=True):
            with self.assertRaises(diagnostic.DiagnosticError):
                entry.preflight_paths(['E:/synthetic/nested/export.jsonl', 'E:/replay.jsonl', 'E:/out.jsonl'])
        self.assertEqual(seen, ['E:\\', 'E:\\synthetic'])

    def test_ps_early_path_checks_have_no_target_probes_or_preparation(self):
        # Every I/O command that the old entry reaches is a spy. No UNC is probed.
        harness = r"""$ErrorActionPreference = 'Stop'
$script:seen = [Collections.Generic.List[string]]::new()
function Test-Path { $script:seen.Add('target_probe'); throw 'SPY' }
function Get-Item { $script:seen.Add('target_probe'); throw 'SPY' }
function Get-Content { $script:seen.Add('config'); throw 'SPY' }
function Import-Module { $script:seen.Add('module'); throw 'SPY' }
function Invoke-QQReadOnlyPreparation { $script:seen.Add('preparation'); throw 'SPY' }
$source = [IO.File]::ReadAllText($env:M14_PS, [Text.Encoding]::UTF8)
# Intercept primitive hooks too, so a regression cannot touch a real path.
$source = $source.Replace('([IO.DriveInfo]::new($root)).DriveType', "`$script:seen.Add('volume'); 3")
$source = $source.Replace('[IO.File]::GetAttributes($path)', "`$script:seen.Add('attributes'); throw 'SPY'")
# Replace only script termination so the harness can return spy counters.
$source = $source.Replace('exit 1', 'return').Replace('exit 0', 'return')
$bad = $env:M14_BAD
$paths = @('E:/synthetic/export.jsonl', 'E:/synthetic/replay.jsonl', 'E:/synthetic/out.jsonl')
$paths[[int]$env:M14_INDEX] = $bad
$raw = & ([scriptblock]::Create($source)) $paths[0] $paths[1] '1' '1' '1' '2' '["integer:2"]' $paths[2]
@{ seen = @($script:seen); result = ($raw | ConvertFrom-Json) } | ConvertTo-Json -Depth 4 -Compress
"""
        import os
        for index in range(3):
            for bad in (r'\\synthetic.invalid\share\x.jsonl', r'\\?\E:\x.jsonl', r'\\.\E:\x.jsonl'):
                with self.subTest(index=index, bad=bad):
                    run = subprocess.run(['pwsh', '-NoProfile', '-Command', harness], capture_output=True,
                        text=True, encoding='utf-8', env=dict(os.environ, M14_PS=str(HERE / 'run_replay_gap.ps1'),
                        M14_BAD=bad, M14_INDEX=str(index)), timeout=30)
                    self.assertEqual(run.returncode, 0, run.stderr)
                    got = json.loads(run.stdout)
                    self.assertEqual(got['seen'], [])
                    self.assertEqual(got['result']['status'], 'DIAGNOSTIC_FAILED')

    def test_ps_injected_volume_and_root_first_attributes_plus_real_local_paths(self):
        harness = r"""$ErrorActionPreference = 'Stop'
$tokens = $null; $errors = $null
$tree = [System.Management.Automation.Language.Parser]::ParseFile($env:M14_PS, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw 'PARSE_FAILED' }
$definition = $tree.Find({ param($n) $n -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -ceq 'Assert-ReplayLocalPaths' }, $true)
if ($null -eq $definition) { throw 'MISSING_PATH_CHECK' }
. ([scriptblock]::Create($definition.Extent.Text))
$script:seen = [Collections.Generic.List[string]]::new()
$refused = $false
try {
    $null = Assert-ReplayLocalPaths -Paths @('E:/synthetic/export.jsonl', 'Q:/replay.jsonl', 'E:/out.jsonl') `
        -DriveQuery { param($root) if ($root -ceq 'Q:\') { 4 } else { 3 } } `
        -AttributeQuery { param($path) $script:seen.Add($path); throw 'UNEXPECTED' }
} catch { $refused = $true }
if (!$refused -or $script:seen.Count -ne 0) { throw 'REMOTE_PROBED' }
$refused = $false
try {
    $null = Assert-ReplayLocalPaths -Paths @('E:/synthetic/nested/export.jsonl', 'E:/replay.jsonl', 'E:/out.jsonl') `
        -DriveQuery { param($root) 3 } `
        -AttributeQuery { param($path) $script:seen.Add($path); if ($path -ceq 'E:\synthetic') { 0x400 } else { 0x10 } }
} catch { $refused = $true }
if (!$refused -or ($script:seen -join '|') -cne 'E:\|E:\synthetic') { throw 'DESCENDANT_PROBED' }
# Only these known synthetic paths use real local attributes.
$safe = @(Assert-ReplayLocalPaths -Paths @($env:M14_EXPORT, $env:M14_REPLAY, $env:M14_OUT))
if ($safe.Count -ne 3) { throw 'LOCAL_PATH_FAILED' }
'LOCAL_AND_SPIES_OK'
"""
        import os
        env = dict(os.environ, M14_PS=str(HERE / 'run_replay_gap.ps1'), M14_EXPORT=str(self.export),
                   M14_REPLAY=str(self.replay), M14_OUT=str(self.root / 'new-counts.jsonl'))
        run = subprocess.run(['pwsh', '-NoProfile', '-Command', harness], capture_output=True,
                             text=True, encoding='utf-8', env=env, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.strip(), 'LOCAL_AND_SPIES_OK')


if __name__ == '__main__':
    unittest.main()
