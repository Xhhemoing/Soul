"""Process-owned OS lock for one local evaluation output directory."""
import functools
import inspect
import os
from pathlib import Path
import threading

from eval_common import EvalError, private_directory

LOCK_NAME = '.soul-eval.run.lock'
_local = threading.local()


class RunLock:
    def __init__(self, directory):
        self.directory = directory
        self.stream = None
        self.borrowed = False

    def __enter__(self):
        directory = private_directory(self.directory)
        self.key = str(directory)
        held = getattr(_local, 'held', None)
        if held is None:
            held = _local.held = set()
        if self.key in held:
            self.borrowed = True
            return self
        path = directory / LOCK_NAME
        if path.is_symlink() or path.exists() and getattr(path.lstat(), 'st_file_attributes', 0) & 0x400:
            raise EvalError('REPARSE_OUTPUT_FORBIDDEN')
        self.stream = path.open('a+b')
        try:
            if path.stat().st_size == 0:
                self.stream.write(b'\0')
                self.stream.flush()
            self.stream.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(self.stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.stream.close()
            self.stream = None
            raise EvalError('RUN_ALREADY_ACTIVE') from None
        held.add(self.key)
        return self

    def __exit__(self, *unused):
        if self.borrowed:
            return
        try:
            self.stream.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(self.stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.stream.fileno(), fcntl.LOCK_UN)
        finally:
            self.stream.close()
            _local.held.remove(self.key)


def validate_output_aliases(out, sources):
    target = Path(out).absolute().resolve()
    for name, value in sources.items():
        if value is None:
            continue
        source = Path(value).absolute().resolve()
        if target == source or target in source.parents or source in target.parents:
            raise EvalError('CACHE_OUTPUT_MUST_BE_SEPARATE' if name == 'cache_dir' else 'RESUME_OUTPUT_MUST_BE_SEPARATE')


def exclusive_run(function):
    signature = inspect.signature(function)
    @functools.wraps(function)
    def wrapped(*args, **kwargs):
        bound = signature.bind(*args, **kwargs)
        bound.apply_defaults()
        out = bound.arguments['out']
        validate_output_aliases(out, {name: bound.arguments.get(name) for name in ('cache_dir', 'resume_from')})
        with RunLock(out):
            return function(*args, **kwargs)
    return wrapped
