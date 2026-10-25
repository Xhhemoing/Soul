"""Run explicitly with the already installed Python/SQLCipher 3.12 runtime.

Every database, identifier, message and key here is synthetic. The real QQ
client is never started or opened. Test output never prints child control URLs.
"""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).parent))
import snapshot_source as source
from test_snapshot_source import blob, field

SYNTHETIC_KEY = 'SynthKey12345678'


class CipherPipelineTests(unittest.TestCase):
    def fixture(self):
        temporary = tempfile.TemporaryDirectory(prefix='synthetic-qq-readonly-', dir=source.reader.ROOT)
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        raw = root / 'raw'
        raw.mkdir()
        api = source.reader.driver()
        for name in ('nt_msg.db', 'group_info.db'):
            encrypted = root / name
            connection = api.connect(str(encrypted))
            source.reader.apply_key(connection, SYNTHETIC_KEY)
            if name == 'nt_msg.db':
                connection.execute('CREATE TABLE group_msg_table ([40001] INTEGER PRIMARY KEY,[40003],[40021],[40027],[40030],[40033],[40050],[40850],[40800])')
                rows = [(1, 1, '10', 7, 10, '2', 1000, 0, blob(1, '合成目标')),
                        (2, 2, '10', 7, 10, '1', 1100, 1,
                         field(40800, field(45002, 7) + field(47402, 1) + field(47404, 1000)) + blob(1, '合成回复')),
                        (3, 3, '10', 7, 10, '3', 1200, 0, blob(2)),
                        (4, 4, '10', 7, 10, '2', 1300, 0, b'broken')]
                connection.executemany('INSERT INTO group_msg_table VALUES (?,?,?,?,?,?,?,?,?)', rows)
            else:
                connection.execute('CREATE TABLE group_list ([60001],[60007])')
                connection.execute('INSERT INTO group_list VALUES (?,?)', ('10', 'SYNTHETIC_TARGET'))
            connection.commit()
            connection.close()
            (raw / name).write_bytes(bytes(1024) + encrypted.read_bytes())
        cfg = {'raw_dir': str(raw), 'work_dir': str(root / 'old-work'),
               'group_name': 'SYNTHETIC_TARGET', 'self_account_id': '1',
               'message_id_column': '40001', 'end_epoch_seconds': 605000}
        # An existing historical work directory is preserved, not consumed.
        Path(cfg['work_dir']).mkdir()
        (Path(cfg['work_dir']) / 'preserve.txt').write_text('synthetic', encoding='utf-8')
        config = root / 'config.json'
        config.write_text(json.dumps(cfg), encoding='utf-8')
        text = root / 'text.jsonl'
        text.write_text(json.dumps({'type': 'header', 'format': 'soul-import-v1', 'version': 1,
                                    'exported_at': '2026-10-24T00:00:00Z'}) + '\n', encoding='utf-8')
        return root, raw, config, text

    def test_bcl_page_authentication_matches_real_sqlcipher(self):
        _, raw, _, _ = self.fixture()
        cs_path = str(Path(__file__).with_name('ReadOnlyQQKey.cs')).replace("'", "''")
        page_path = str(raw / 'nt_msg.db').replace("'", "''")
        script = f"""$ErrorActionPreference = 'Stop'
Add-Type -Path '{cs_path}'
$page = [IO.File]::ReadAllBytes('{page_path}')[0..5119]
$key = [Text.Encoding]::ASCII.GetBytes('SynthKey12345678')
if (-not [Soul.QQReadOnly.ReadOnlyQQKey]::VerifyPage($page,$key)) {{ throw 'SYNTHETIC_CIPHER_MISMATCH' }}
$key[0] = $key[0] -bxor 1
if ([Soul.QQReadOnly.ReadOnlyQQKey]::VerifyPage($page,$key)) {{ throw 'WRONG_KEY_ACCEPTED' }}
"""
        result = subprocess.run(['pwsh', '-NoProfile', '-Command', script], capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, 'BCL vs SQLCipher cross-check failed; inspect source/test locally')
        self.assertEqual(result.stdout, b'')

    def test_actual_sqlcipher_bundle_and_repeat_read_keep_old_work(self):
        root, _, config, text = self.fixture()
        before = set(source.reader.ROOT.glob('qq-readonly-*'))
        for _ in range(2):
            bundle = source.load_bundle(config, SYNTHETIC_KEY, text)
            self.assertEqual(bundle['message_coverage_summary']['window_rows'], 4)
            self.assertEqual(bundle['message_coverage_summary']['quoted_text_rows'], 1)
            self.assertEqual(bundle['message_coverage_summary']['undecoded_rows'], 1)
            self.assertEqual(bundle['source_rows_preview'][1]['direct_text'], '合成回复')
            self.assertEqual(bundle['summary']['qualified_candidates'], 0)
            source.preview._clear(bundle)
        self.assertEqual(set(source.reader.ROOT.glob('qq-readonly-*')), before)
        self.assertEqual((root / 'old-work/preserve.txt').read_text(encoding='utf-8'), 'synthetic')

    def test_wrong_key_cleans_only_owned_scratch_and_emits_no_body(self):
        root, _, config, text = self.fixture()
        before = set(source.reader.ROOT.glob('qq-readonly-*'))
        with self.assertRaisesRegex(Exception, '^DATABASE_UNREADABLE$'):
            source.load_bundle(config, 'WrongKey12345678', text)
        self.assertEqual(set(source.reader.ROOT.glob('qq-readonly-*')), before)
        self.assertTrue((root / 'old-work/preserve.txt').is_file())

    def test_real_cli_loopback_data_and_close(self):
        _, _, config, text = self.fixture()
        child = subprocess.Popen([sys.executable, '-B', str(Path(source.__file__)), '--config', str(config),
                                  '--text-slice', str(text), '--recover-quoted-text', '--ttl-seconds', '5'],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                 encoding='utf-8')
        try:
            child.stdin.write(json.dumps({'key': SYNTHETIC_KEY}) + '\n')
            child.stdin.close()
            ready = json.loads(child.stdout.readline())
            self.assertEqual(ready['status'], 'READY')
            url = ready['url']
            origin = url.rstrip('/').rsplit('/', 1)[0]
            with urlopen(Request(url + 'data', headers={'Origin': origin}), timeout=5) as response:
                payload = json.load(response)
            self.assertEqual(payload['bundle']['message_coverage_summary']['window_rows'], 4)
            self.assertEqual(len(payload['bundle']['source_rows_preview']), 4)
            self.assertEqual(payload['bundle']['source_state'], 'historical_snapshot')
            with urlopen(Request(url + 'close', data=b'', headers={'Origin': origin}, method='POST'), timeout=5):
                pass
            closed = json.loads(child.stdout.readline())
            self.assertEqual(closed, {'status': 'CLOSED', 'reason': 'user_closed'})
            self.assertEqual(child.wait(timeout=5), 0)
            self.assertEqual(child.stdout.read(), '')
            self.assertEqual(child.stderr.read(), '')
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)
            child.stdout.close()
            child.stderr.close()

    def test_native_passive_scan_keeps_synthetic_process_alive(self):
        root, raw, _, _ = self.fixture()
        executable = root / 'QQ.exe'
        compiler = Path('C:/Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe')
        compiled = subprocess.run([str(compiler), '/nologo', '/platform:x64', '/out:' + str(executable),
                                   str(Path(__file__).with_name('TestQQProcess.cs'))], capture_output=True, timeout=30)
        self.assertEqual(compiled.returncode, 0, 'synthetic fixture compilation failed')
        child = subprocess.Popen([str(executable)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True, encoding='utf-8')
        try:
            self.assertEqual(child.stdout.readline().strip(), 'SYNTHETIC_READY')
            module = str(Path(__file__).with_name('QQReadOnlyPreparation.psm1')).replace("'", "''")
            image = str(executable).replace("'", "''")
            page = str(raw / 'nt_msg.db').replace("'", "''")
            script = f"""$ErrorActionPreference = 'Stop'
Import-Module '{module}' -Force
$seen = @{{ consumed = $false }}
$consume = [Action[string]] {{ param($candidate)
 if ($candidate -cne 'SynthKey12345678') {{ throw 'WRONG_SYNTHETIC_KEY' }}
 [Console]::Write($candidate)
 [Console]::Error.Write($candidate)
 Write-Output $candidate
 $seen.consumed = $true
}}.GetNewClosure()
$outcome = Invoke-QQReadOnlyPreparation -QQExePath '{image}' -EncryptedDatabasePath '{page}' -Consumer $consume -ProcessId {child.pid} -TimeoutSeconds 30
if ($outcome.Code -cne 'CONSUMED' -or -not $seen.consumed) {{ throw ('SYNTHETIC_SCAN_' + $outcome.Code) }}
$process = Get-Process -Id {child.pid}
try {{ $created = $process.StartTime.ToUniversalTime().ToFileTimeUtc() }} finally {{ $process.Dispose() }}
$changed = [Soul.QQReadOnly.ReadOnlyQQKey]::ScanAndConsume({child.pid},'{image}',$created+1,'{page}',$consume,1,1048576)
if ($changed -cne 'TARGET_CHANGED') {{ throw 'IDENTITY_REUSE_ACCEPTED' }}
"""
            result = subprocess.run(['pwsh', '-NoProfile', '-Command', script], capture_output=True, timeout=45)
            # This diagnostic contains only controlled fixture errors/fixed codes.
            self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', errors='replace'))
            self.assertEqual(result.stdout, b'')
            self.assertEqual(result.stderr, b'')
            self.assertIsNone(child.poll(), 'read-only scanner must leave the target process running')
        finally:
            child.stdin.write('\n')
            child.stdin.close()
            child.wait(timeout=5)
            child.stdout.close()
            child.stderr.close()


if __name__ == '__main__':
    unittest.main()
