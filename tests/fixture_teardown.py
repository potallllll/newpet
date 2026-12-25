"""Shutdown tools for disposable test processes only. No process or service discovery."""
import errno
import socket
import subprocess
import time
from contextlib import contextmanager
from dataclasses import dataclass, field


@dataclass(frozen=True)
class OwnedChild:
    """Capture the handle, PID and invocation at creation; never target by executable name or PID alone."""
    handle: subprocess.Popen = field(repr=False)
    pid: int
    argv: tuple = field(repr=False)  # Redis args include its short-lived test password.

    @classmethod
    def start(cls, argv, **kwargs):
        handle = subprocess.Popen(argv, **kwargs)
        return cls(handle, handle.pid, tuple(argv))

    def matches(self, handle):
        return (isinstance(handle, subprocess.Popen) and self.handle is handle and
                self.pid == handle.pid and self.argv == tuple(handle.args))

    def stop(self, handle, *, grace=20, hard=30):
        if not self.matches(handle):
            raise RuntimeError("refusing to signal a process not owned by this fixture")
        def signal(operation):
            try:
                operation()
            except OSError:
                if handle.poll() is None:  # only ignore a process which actually exited in the race
                    raise
        if handle.poll() is None:
            signal(handle.terminate)
        try:
            handle.wait(timeout=grace)
        except subprocess.TimeoutExpired:
            if handle.poll() is None:
                signal(handle.kill)
            try:
                handle.wait(timeout=hard)
            except subprocess.TimeoutExpired:
                raise RuntimeError(f"owned fixture process {self.pid} did not exit after forced stop") from None
        if handle.poll() is None:
            raise RuntimeError(f"owned fixture process {self.pid} is still running")


def cleanup_steps(steps, primary=None):
    """Try every owned cleanup; keep a failing business assertion primary and attach cleanup failures."""
    failures=[]
    for name, action in steps:
        try:
            action()
        except BaseException as exc:
            failures.append((name,exc))
    if not failures:
        return
    if primary is None:
        name, primary=failures.pop(0)
        primary.add_note("failed fixture cleanup: " + name)
        for name, exc in failures:
            primary.add_note(f"additional fixture cleanup failure ({name}): {type(exc).__name__}: {exc}")
        raise primary
    for name, exc in failures:
        primary.add_note(f"additional fixture cleanup failure ({name}): {type(exc).__name__}: {exc}")

@contextmanager
def cleanup_scope(steps):
    """Do not let temporary-directory cleanup replace an already failing business assertion."""
    try:
        yield
    except BaseException as primary:
        cleanup_steps(steps, primary)
        raise
    else:
        cleanup_steps(steps)


def assert_closed_loopback_port(port, timeout=5):
    """Read-only verification of an already-authenticated test endpoint, never target its new occupant."""
    deadline=time.monotonic()+timeout
    while True:
        with socket.socket() as probe:
            # Windows may take roughly two seconds to report refusal; a timeout is not proof.
            probe.settimeout(max(.01,min(3.0,deadline-time.monotonic())))
            code=probe.connect_ex(("127.0.0.1",port))
        if code in (errno.ECONNREFUSED,10061):  # Windows WSAECONNREFUSED
            return
        if time.monotonic()>=deadline:
            raise RuntimeError(f"closure of verified fixture endpoint {port} not confirmed (status {code}); not signalling its occupant")
        time.sleep(.1)
