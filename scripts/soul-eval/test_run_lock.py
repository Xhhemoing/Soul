"""OS run ownership tests; child processes touch only temporary files."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent))
from eval_common import EvalError
from test_support import module


class RunLockTests(unittest.TestCase):
    def test_other_process_cannot_take_active_run_and_exit_releases_ownership(self):
        lock = module('run_lock')
        self.assertIsNotNone(lock, 'OS run ownership is missing')
        script = "import sys\nsys.path.insert(0,sys.argv[1])\nfrom run_lock import RunLock\nwith RunLock(sys.argv[2]):\n print('LOCKED',flush=True)\n sys.stdin.readline()\n"
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary) / 'run'
            child = subprocess.Popen([sys.executable, '-B', '-c', script, str(Path(__file__).parent), str(out)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8')
            try:
                self.assertEqual(child.stdout.readline().strip(), 'LOCKED')
                with self.assertRaises(EvalError) as error:
                    with lock.RunLock(out):
                        self.fail('second process acquired an active run')
                self.assertEqual(str(error.exception), 'RUN_ALREADY_ACTIVE')
                from test_context_eval import ContextBridge, context_cases
                from test_support import synthetic_messages
                bridge = ContextBridge()
                with self.assertRaises(EvalError) as error:
                    module('context_eval').run_context_eval(context_cases(1), synthetic_messages(), bridge, out, resume=True)
                self.assertEqual(str(error.exception), 'RUN_ALREADY_ACTIVE')
                self.assertEqual(bridge.calls, [])
            finally:
                child.communicate('\n', timeout=10)
            self.assertEqual(child.returncode, 0)
            with lock.RunLock(out):
                with lock.RunLock(out):
                    pass

    def test_abnormal_process_exit_releases_the_os_lock(self):
        lock = module('run_lock')
        self.assertIsNotNone(lock, 'OS run ownership is missing')
        script = "import os,sys\nsys.path.insert(0,sys.argv[1])\nfrom run_lock import RunLock\nwith RunLock(sys.argv[2]): os._exit(9)\n"
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary) / 'run'
            result = subprocess.run([sys.executable, '-B', '-c', script, str(Path(__file__).parent), str(out)],
                capture_output=True, text=True, encoding='utf-8', timeout=10)
            self.assertEqual(result.returncode, 9)
            with lock.RunLock(out):
                pass


if __name__ == '__main__':
    unittest.main()
