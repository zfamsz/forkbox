"""Unit tests for forkbox CLI plumbing, using a fake `vx` on PATH.

Run: python3 -m unittest discover tests
The real end-to-end proof is demo.sh against a live Virtax cluster.
"""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest

FAKE_VX = r'''#!/usr/bin/env python3
import json, sys
args = [a for a in sys.argv[1:] if a != "--json"]
joined = " ".join(args)
if joined.startswith("network create"):
    print(json.dumps({"id": "net_test"}))
elif joined.startswith("disk from-image"):
    print(json.dumps({"id": "dsk_template"}))
elif joined.startswith("disk copy"):
    print(json.dumps({"id": "dsk_copy"}))
elif joined.startswith("disk wait"):
    print(json.dumps({"id": args[-1], "ready": True}))
elif joined.startswith("machine create"):
    print(json.dumps({"id": "mch_test"}))
elif joined.startswith("machine capture"):
    print(json.dumps({"id": "pnt_test", "ready": True,
                      "disks": [{"disk": "dsk_point", "name": "boot"}]}))
elif joined.startswith("point get"):
    print(json.dumps({"id": "pnt_test", "ready": True,
                      "disks": [{"disk": "dsk_point", "name": "boot"}]}))
elif joined.startswith("machine get"):
    print(json.dumps({"id": args[-1], "phase": "running"}))
elif joined.startswith("machine exec"):
    print("clean-template")
else:
    print(json.dumps({"ok": True}))
'''

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ForkboxTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        bindir = os.path.join(self.tmp.name, "bin")
        os.makedirs(bindir)
        vx = os.path.join(bindir, "vx")
        with open(vx, "w") as f:
            f.write(FAKE_VX)
        os.chmod(vx, os.stat(vx).st_mode | stat.S_IEXEC)
        self.env = dict(os.environ,
                        PATH=bindir + os.pathsep + os.environ["PATH"],
                        FORKBOX_STATE=os.path.join(self.tmp.name, "state.json"))

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        proc = subprocess.run(
            [sys.executable, os.path.join(HERE, "forkbox.py"), *args],
            capture_output=True, text=True, env=self.env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def test_template_fork_rollback_discard(self):
        out = self.run_cli("template")
        self.assertIn("Template ready", out)
        out = self.run_cli("fork", "task-1")
        self.assertIn("running", out)
        out = self.run_cli("exec", "task-1", "cat", "/forkbox-marker.txt")
        self.assertIn("clean-template", out)
        self.run_cli("hibernate", "task-1")
        self.run_cli("wake", "task-1")
        out = self.run_cli("rollback", "task-1")
        self.assertIn("rolled back", out)
        out = self.run_cli("list")
        self.assertIn("task-1", out)
        self.run_cli("discard", "task-1")
        with open(self.env["FORKBOX_STATE"]) as f:
            self.assertEqual(json.load(f)["forks"], {})

    def test_fork_without_template_fails(self):
        proc = subprocess.run(
            [sys.executable, os.path.join(HERE, "forkbox.py"), "fork", "x"],
            capture_output=True, text=True, env=self.env)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("no template", proc.stderr + proc.stdout)


if __name__ == "__main__":
    unittest.main()
