"""Exercise extracted CPED definitions only; never import their CSV/network entry."""
import ast
import collections
import concurrent.futures
import json
from pathlib import Path
import random
import re
import sys
import threading
import types
import unittest
from urllib.error import HTTPError


ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = tuple(
    ROOT / "research" / "experiments" / "EXP-006-auto-replay-eval" / name
    for name in ("cped_pilot.py", "cped_round2.py")
)
DEFINITIONS = {
    "CpedDispatchStopped", "chat", "_result_or_stop", "fmt_ctx", "disc_job", "ref_job",
}
STATE = {"_dispatch_lock", "_dispatch_refusal"}


class Request:
    def __init__(self, url, data, headers):
        self.url, self.data, self.headers = url, data, headers


class Response:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps({
            "choices": [{"message": {"content": " synthetic answer "}}],
            "usage": {"prompt_tokens": 7, "completion_tokens": 2},
        }).encode()


def extracted(path, opener, sleeps):
    """Allow only named definitions and checked lock/latch initializers."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    nodes = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in DEFINITIONS:
            nodes.append(node)
        elif isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id in STATE for target in node.targets
        ):
            names = [target.id for target in node.targets if isinstance(target, ast.Name)]
            if len(names) != len(node.targets) or not set(names) <= STATE:
                raise AssertionError("unexpected dispatch initializer targets")
            value = node.value
            if names == ["_dispatch_refusal"]:
                if not isinstance(value, ast.Constant) or value.value is not None:
                    raise AssertionError("unexpected refusal initializer")
            elif not (
                names == ["_dispatch_lock"] and isinstance(value, ast.Call)
                and isinstance(value.func, ast.Attribute) and value.func.attr == "Lock"
                and isinstance(value.func.value, ast.Name)
                and value.func.value.id == "threading" and not value.args and not value.keywords
            ):
                raise AssertionError("unexpected dispatch lock initializer")
            nodes.append(node)
    namespace = {
        "json": json, "threading": threading,
        "time": types.SimpleNamespace(sleep=sleeps.append),
        "urllib": types.SimpleNamespace(
            request=types.SimpleNamespace(Request=Request, urlopen=opener),
            error=types.SimpleNamespace(HTTPError=HTTPError),
        ),
        "os": types.SimpleNamespace(environ={}),
        "API": "https://synthetic.invalid/chat", "JUDGE_MODEL": "synthetic-judge",
        "random": random.Random(7), "re": re,
        "VARIANTS": ["synthetic"], "DISC_SYS": "synthetic", "REF_SYS": "synthetic",
        "cases": [{"ctx": [["peer", "synthetic question"]], "owner": "owner",
                   "real": "synthetic reference", "gen": {"synthetic": "synthetic draft"}}],
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), namespace)
    return tree, namespace


def refusal(code):
    return HTTPError("https://synthetic.invalid/chat", code, "synthetic private detail", {}, None)


def call_chat(namespace):
    return namespace["chat"]("synthetic-generator", [{"role": "user", "content": "synthetic"}])


class CpedRefusalTests(unittest.TestCase):
    def test_structured_401_and_403_are_not_retried_or_slept(self):
        for path in SCRIPTS:
            for code in (401, 403):
                with self.subTest(script=path.name, code=code):
                    attempts, sleeps = [], []

                    def opener(request, **_kwargs):
                        attempts.append(request)
                        raise refusal(code)

                    _, namespace = extracted(path, opener, sleeps)
                    with self.assertRaises(RuntimeError) as stopped:
                        call_chat(namespace)
                    self.assertEqual(len(attempts), 1)
                    self.assertEqual(sleeps, [])
                    self.assertEqual(str(stopped.exception), f"HTTP_{code}")
                    self.assertNotIn("synthetic private detail", str(stopped.exception))

    def test_first_refusal_stays_latched_across_generation_and_judge_calls(self):
        for path in SCRIPTS:
            with self.subTest(script=path.name):
                attempts, sleeps = [], []

                def opener(request, **_kwargs):
                    attempts.append(request)
                    raise refusal(401 if len(attempts) == 1 else 403)

                _, namespace = extracted(path, opener, sleeps)
                for job in (lambda: call_chat(namespace),
                            lambda: namespace["disc_job"](0, "synthetic"),
                            lambda: namespace["ref_job"](0)):
                    with self.assertRaises(RuntimeError) as stopped:
                        job()
                    self.assertEqual(str(stopped.exception), "HTTP_401")
                self.assertEqual(len(attempts), 1)
                self.assertEqual(sleeps, [])

    def test_either_judge_refusal_propagates_and_stops_the_other_judge(self):
        for path in SCRIPTS:
            for first in ("disc_job", "ref_job"):
                with self.subTest(script=path.name, first=first):
                    attempts, sleeps = [], []

                    def opener(request, **_kwargs):
                        attempts.append(request)
                        raise refusal(403)

                    _, namespace = extracted(path, opener, sleeps)
                    jobs = {"disc_job": lambda: namespace["disc_job"](0, "synthetic"),
                            "ref_job": lambda: namespace["ref_job"](0)}
                    with self.assertRaises(RuntimeError):
                        jobs[first]()
                    with self.assertRaises(RuntimeError):
                        jobs["ref_job" if first == "disc_job" else "disc_job"]()
                    self.assertEqual(len(attempts), 1)
                    self.assertEqual(sleeps, [])

    def test_twelve_workers_and_queued_tasks_open_only_the_first_refused_request(self):
        for path in SCRIPTS:
            for code in (401, 403):
                with self.subTest(script=path.name, code=code):
                    entered, release = threading.Event(), threading.Event()
                    attempts, sleeps = [], []
                    count_lock = threading.Lock()

                    def opener(request, **_kwargs):
                        with count_lock:
                            index = len(attempts)
                            attempts.append(request)
                        if index == 0:
                            entered.set()
                            if not release.wait(5):
                                raise AssertionError("synthetic worker was not released")
                            raise refusal(code)
                        return Response()

                    _, namespace = extracted(path, opener, sleeps)

                    def run():
                        try:
                            return call_chat(namespace)
                        except RuntimeError as error:
                            return error

                    with concurrent.futures.ThreadPoolExecutor(12) as executor:
                        futures = [executor.submit(run) for _ in range(36)]
                        try:
                            self.assertTrue(entered.wait(5))
                        finally:
                            release.set()
                        results = [future.result(timeout=10) for future in futures]
                    self.assertEqual(len(attempts), 1)
                    self.assertEqual(sleeps, [])
                    self.assertTrue(all(isinstance(result, RuntimeError) for result in results))
                    self.assertEqual({str(result) for result in results}, {f"HTTP_{code}"})

    def test_non_refusal_errors_still_retry_and_free_text_401_is_not_a_refusal(self):
        for path in SCRIPTS:
            for error in (refusal(503), ValueError("401 is synthetic free text")):
                with self.subTest(script=path.name, error=type(error).__name__):
                    attempts, sleeps = [], []

                    def opener(request, **_kwargs):
                        attempts.append(request)
                        if len(attempts) <= 3:
                            raise error
                        return Response()

                    _, namespace = extracted(path, opener, sleeps)
                    text, usage = call_chat(namespace)
                    self.assertTrue(text.startswith("<<ERROR "))
                    self.assertEqual(usage, {})
                    self.assertEqual(sleeps, [2, 5, 8])
                    self.assertEqual(call_chat(namespace), (
                        "synthetic answer", {"prompt_tokens": 7, "completion_tokens": 2},
                    ))
                    self.assertEqual(len(attempts), 4)

    def test_success_keeps_request_and_result_shape(self):
        for path in SCRIPTS:
            with self.subTest(script=path.name):
                attempts, sleeps = [], []

                def opener(request, **kwargs):
                    attempts.append((request, kwargs))
                    return Response()

                _, namespace = extracted(path, opener, sleeps)
                result = namespace["chat"]("synthetic-model", [{"role": "user", "content": "hello"}], temperature=0.25)
                self.assertEqual(result, ("synthetic answer", {"prompt_tokens": 7, "completion_tokens": 2}))
                request, kwargs = attempts[0]
                self.assertEqual(json.loads(request.data), {
                    "model": "synthetic-model", "messages": [{"role": "user", "content": "hello"}],
                    "stream": False, "temperature": 0.25,
                })
                self.assertEqual(kwargs, {"timeout": 180})
                self.assertEqual(sleeps, [])

    def test_actual_generation_and_judge_pool_blocks_cancel_queued_work_on_refusal(self):
        for path in SCRIPTS:
            for phase in (0, 1):
                with self.subTest(script=path.name, phase=phase):
                    def never_open(*_args, **_kwargs):
                        raise AssertionError("pool cancellation test must not open a request")

                    tree, namespace = extracted(path, never_open, [])
                    stopped = namespace.get("CpedDispatchStopped", RuntimeError)("HTTP_403")
                    submitted = []

                    class Pending:
                        def __init__(self, first):
                            self.first, self.cancel_requested = first, False

                        def result(self):
                            if self.first:
                                raise stopped
                            raise AssertionError("work after refusal was consumed")

                        def cancel(self):
                            self.cancel_requested = True
                            return True

                    class Pool:
                        def __init__(self, *_args):
                            pass

                        def __enter__(self):
                            return self

                        def __exit__(self, *_args):
                            return False

                        def submit(self, *_args):
                            future = Pending(not submitted)
                            submitted.append(future)
                            return future

                    namespace.update({
                        "cf": types.SimpleNamespace(ThreadPoolExecutor=Pool, as_completed=iter),
                        "GEN_MODEL": "synthetic", "jobs": [(0, "synthetic", [])] * 4,
                        "usage_tot": collections.Counter(),
                    })
                    pools = [node for node in tree.body if isinstance(node, ast.With)
                             and any(isinstance(item.context_expr, ast.Call)
                                     and isinstance(item.context_expr.func, ast.Attribute)
                                     and item.context_expr.func.attr == "ThreadPoolExecutor"
                                     for item in node.items)]
                    self.assertEqual(len(pools), 2)
                    with self.assertRaises(RuntimeError):
                        exec(compile(ast.Module(body=[pools[phase]], type_ignores=[]), str(path), "exec"), namespace)
                    self.assertGreater(len(submitted), 1)
                    self.assertTrue(all(future.cancel_requested for future in submitted[1:]))

    def test_entry_accepts_only_current_models(self):
        cases = (
            (["cped"], True),
            (["cped", "gpt-6-sol", "gpt-6.1-sol"], True),
            (["cped", "gpt-6.1-sol", "gpt-5.6-sol"], False),
            (["cped", "gpt-6-luna", "gpt-6-sol"], False),
        )
        for path in SCRIPTS:
            body = ast.parse(path.read_text(encoding="utf-8"), filename=str(path)).body
            start = next(index for index, node in enumerate(body) if isinstance(node, ast.Assign)
                         and any(isinstance(target, ast.Name) and target.id == "GEN_MODEL" for target in node.targets))
            entry = compile(ast.Module(body=body[start:start + 3], type_ignores=[]), str(path), "exec")
            for argv, accepted in cases:
                with self.subTest(script=path.name, argv=argv):
                    namespace = {"sys": types.SimpleNamespace(argv=argv, exit=sys.exit)}
                    if accepted:
                        exec(entry, namespace)
                        self.assertLessEqual({namespace["GEN_MODEL"], namespace["JUDGE_MODEL"]}, {"gpt-6.1-sol", "gpt-6-sol"})
                    else:
                        with self.assertRaises(SystemExit):
                            exec(entry, namespace)


if __name__ == "__main__":
    unittest.main()
