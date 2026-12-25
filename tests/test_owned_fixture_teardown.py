"""Use real owned OS processes; inject only the two otherwise timing-dependent signal failures."""
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest

from fixture_teardown import OwnedChild, assert_closed_loopback_port, cleanup_scope, cleanup_steps
from native_fixture import DisposableServices, MysqlFixtureError

NATIVE_PYTHON = getattr(sys, "_base_executable", None) or sys.executable  # avoid a Windows venv launcher proxy
SLEEP=[NATIVE_PYTHON,"-c","import time;time.sleep(40)"]


class DroppedSoftSignal(subprocess.Popen):
    def terminate(self):
        self.soft_calls+=1

    def kill(self):
        self.hard_calls+=1
        return super().kill()


class UnresponsiveProcess(DroppedSoftSignal):
    def kill(self):
        self.hard_calls+=1


def start(kind=subprocess.Popen, args=None):
    p=kind(args or SLEEP)
    p.soft_calls=p.hard_calls=0
    return OwnedChild(p,p.pid,tuple(p.args))


def rescue(owned):
    # Always clean deliberately fault-injected children even when the assertion under test fails.
    p=owned.handle
    if p.poll() is None: subprocess.Popen.kill(p)
    p.wait(timeout=10)


def stubborn_worker(primary=False):
    a,b,c=start(UnresponsiveProcess),start(),start()
    error=None
    try:
        try:
            if primary: raise ValueError("original business assertion")
        except BaseException as exc:
            error=exc
            raise
        finally:
            cleanup_steps([
                ("JVM",lambda:a.stop(a.handle,grace=.1,hard=.1)),
                ("first dependency",lambda:b.stop(b.handle)),
                ("second dependency",lambda:c.stop(c.handle))],error)
    finally:
        print(json.dumps(dict(fault_seen_alive=a.handle.poll() is None,
                              dependencies_closed=[b.handle.poll() is not None,c.handle.poll() is not None])),flush=True)
        for x in (a,b,c):rescue(x)


class TeardownTest(unittest.TestCase):
    def test_only_the_original_handle_and_identity_can_be_signalled(self):
        a,b=start(),start()
        try:
            for record,handle in ((a,b.handle),(OwnedChild(a.handle,a.pid+1,a.argv),a.handle),
                                  (OwnedChild(a.handle,a.pid,("different",)),a.handle)):
                with self.assertRaisesRegex(RuntimeError,"not owned"):
                    record.stop(handle,grace=.05,hard=.05)
            self.assertIsNone(a.handle.poll());self.assertIsNone(b.handle.poll())
            a.stop(a.handle);self.assertIsNotNone(a.handle.returncode)
            self.assertIsNone(b.handle.poll())  # same executable, other PID, not targeted
        finally:
            for x in (a,b):rescue(x)

    def test_soft_timeout_forces_this_real_child_and_releases_its_file(self):
        with tempfile.TemporaryDirectory(prefix="newpet-owned-child-") as tmp:
            d=Path(tmp);held=d/"held";ready=d/"ready"
            script="import sys,time,pathlib; h=open(sys.argv[1],'wb');pathlib.Path(sys.argv[2]).touch();time.sleep(40)"
            item=start(DroppedSoftSignal,[NATIVE_PYTHON,"-c",script,str(held),str(ready)])
            try:
                until=time.monotonic()+10
                while not ready.exists() and time.monotonic()<until:time.sleep(.02)
                self.assertTrue(ready.exists());item.stop(item.handle,grace=.1,hard=10)
                self.assertEqual((item.handle.soft_calls,item.handle.hard_calls),(1,1))
                self.assertIsNotNone(item.handle.poll());held.unlink()
                item.stop(item.handle);self.assertEqual(item.handle.hard_calls,1)
            finally:rescue(item)

    def test_unrecoverable_child_fails_after_other_resources_close(self):
        for mode in ("hard-failure","primary-failure"):
            with self.subTest(mode=mode):
                p=subprocess.run([sys.executable,__file__,mode],text=True,capture_output=True,timeout=30)
                self.assertNotEqual(p.returncode,0)
                self.assertEqual(json.loads(p.stdout),dict(fault_seen_alive=True,dependencies_closed=[True,True]))
                self.assertIn("did not exit after forced stop",p.stderr)
                if mode=="primary-failure":
                    self.assertIn("ValueError: original business assertion",p.stderr)
                    self.assertIn("additional fixture cleanup failure (JVM)",p.stderr)

    def test_directory_cleanup_does_not_replace_primary_and_is_an_error_on_its_own(self):
        def locked():
            raise PermissionError("injected locked fixture folder")
        with self.assertRaisesRegex(ValueError,"business comes first") as failed:
            with cleanup_scope([("test folder",locked)]):
                raise ValueError("business comes first")
        self.assertTrue(any("test folder" in n and "PermissionError" in n for n in failed.exception.__notes__))
        with self.assertRaisesRegex(PermissionError,"locked fixture folder"):
            with cleanup_scope([("test folder",locked)]):
                pass

    def test_loopback_check_fails_on_listener_without_stopping_it(self):
        with socket.socket() as server:
            server.bind(("127.0.0.1",0));server.listen(8)
            port=server.getsockname()[1]
            with self.assertRaisesRegex(RuntimeError,"not confirmed"):
                assert_closed_loopback_port(port,timeout=.15)
            with socket.create_connection(("127.0.0.1",port),timeout=1):
                pass  # the check did not terminate an unknown occupant
        assert_closed_loopback_port(port,timeout=5)

    def test_native_cleanup_continues_on_bad_handle_and_closes_log(self):
        first,second=start(),start()
        n=DisposableServices.__new__(DisposableServices)
        n.processes=[first.handle,second.handle]
        n.owned={first.handle:first,second.handle:OwnedChild(second.handle,second.pid+1,second.argv)}
        n.verified=False
        n.log=tempfile.TemporaryFile()
        def unavailable(*_):raise MysqlFixtureError("injected control channel disconnect")
        n.sql=unavailable
        try:
            with self.assertRaisesRegex(RuntimeError,"not owned"):n.stop()
            self.assertIsNotNone(first.handle.poll());self.assertIsNone(second.handle.poll());self.assertTrue(n.log.closed)
        finally:
            for x in (first,second):rescue(x)
            n.log.close()


if __name__=="__main__":
    if len(sys.argv)==2 and sys.argv[1] in ("hard-failure","primary-failure"):
        stubborn_worker(sys.argv[1]=="primary-failure")
    else:
        unittest.main(verbosity=2)
