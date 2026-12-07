"""dev/rig.d/systemctl-user.py: the rig's user manager.

    python3 test/test_rig_systemctl.py

The sandbox has no systemd, so the rig stands one in for the plugin's
background-service path. Pinned here: the CLI's probe (`show-environment`)
answers, a missing unit reads as systemd reads it, a unit in the form the
Paperclip CLI writes starts with its Environment= and WorkingDirectory=, a stop
ends every process the unit started (a child in a session of its own too, as
a cgroup would), enable and disable follow the default.target.wants link, a
unit that dies reads as failed until reset-failed, and anything it does not
model (the system manager, an unknown verb) fails rather than pretends.
"""

import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(os.path.dirname(HERE), "dev", "rig.d", "systemctl-user.py")
UNIT = "paperclipai.service"
sys.dont_write_bytecode = True

# The unit as the Paperclip CLI renders it, with a stand-in for the server: it
# writes what it was given, starts a child in a session of its own (as the
# embedded Postgres is), and waits.
SERVER = r"""#!/bin/bash
{ echo "home=$PAPERCLIP_HOME"; echo "managed=$PAPERCLIP_SERVICE_MANAGED"; echo "cwd=$PWD";
  echo "rig=$OPR_RIG_ID"; echo "args=$*"; } >"%(out)s"
setsid sleep 600 &
echo $! >"%(out)s.child"
exec sleep 600
"""

UNIT_TEXT = """[Unit]
Description=Paperclip AI (default)
After=network.target

[Service]
Type=notify
NotifyAccess=all
ExecStart="%(shim)s" run --instance "default"
Environment="PAPERCLIP_SERVICE_MANAGED=1"
Environment="PAPERCLIP_INSTANCE_ID=default"
Environment="PAPERCLIP_HOME=%(home)s/.paperclip"
WorkingDirectory=%%h
Restart=always
RestartSec=5
TimeoutStopSec=5

[Install]
WantedBy=default.target
"""


def gone(pid, wait=10.0):
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        try:
            with open("/proc/%d/stat" % pid) as handle:
                if handle.read().rsplit(")", 1)[1].split()[0] in "ZX":
                    return True
        except OSError:
            return True
        time.sleep(0.1)
    return False


class Manager(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = self._tmp.name
        self.home = os.path.join(root, "home")
        self.runtime = os.path.join(root, "run")
        os.makedirs(os.path.join(self.home, ".config", "systemd", "user"))
        os.makedirs(self.runtime, mode=0o700)
        self.out = os.path.join(root, "server.out")
        self.env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": self.home,
                    "XDG_RUNTIME_DIR": self.runtime, "OPR_RIG_ID": "rig-test-%d" % os.getpid(),
                    "RIG_STUB_LOG": os.path.join(root, "stubs.log")}
        self.addCleanup(self.ctl, "stop", UNIT)

    def ctl(self, *args, user=True):
        argv = [sys.executable, TOOL] + (["--user"] if user else []) + list(args)
        return subprocess.run(argv, env=self.env, capture_output=True, text=True, timeout=60)

    def show(self):
        result = self.ctl("show", UNIT, "--property=LoadState,ActiveState",
                          "--property=UnitFileState", "--property=MainPID")
        self.assertEqual(result.returncode, 0, result.stderr)
        return dict(line.split("=", 1) for line in result.stdout.splitlines())

    def write_unit(self, server=SERVER):
        shim = os.path.join(self.home, ".local", "bin", "paperclipai")
        os.makedirs(os.path.dirname(shim))
        with open(shim, "w") as handle:
            handle.write(server % {"out": self.out})
        os.chmod(shim, 0o755)
        with open(os.path.join(self.home, ".config", "systemd", "user", UNIT), "w") as handle:
            handle.write(UNIT_TEXT % {"shim": shim, "home": self.home})

    def wait_for(self, path):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not os.path.exists(path):
            time.sleep(0.1)
        return os.path.exists(path)

    def test_the_cli_probe_answers(self):
        result = self.ctl("show-environment")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("HOME=%s" % self.home, result.stdout.splitlines())

    def test_a_missing_unit_reads_as_systemd_reads_it(self):
        props = self.show()
        self.assertEqual(props["LoadState"], "not-found")
        self.assertEqual(props["ActiveState"], "inactive")
        self.assertEqual(props["UnitFileState"], "")
        self.assertEqual(self.ctl("start", UNIT).returncode, 5)
        self.assertEqual(self.ctl("is-active", UNIT).returncode, 3)

    def test_start_stop_and_the_whole_unit(self):
        self.write_unit()
        self.assertEqual(self.ctl("daemon-reload").returncode, 0)
        self.assertEqual(self.show()["LoadState"], "loaded")
        result = self.ctl("start", UNIT)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.wait_for(self.out + ".child"))
        props = self.show()
        self.assertEqual(props["ActiveState"], "active")
        main = int(props["MainPID"])
        self.assertGreater(main, 0)
        with open(self.out) as handle:
            seen = dict(line.rstrip("\n").split("=", 1) for line in handle)
        self.assertEqual(seen["home"], self.home + "/.paperclip")
        self.assertEqual(seen["managed"], "1")
        self.assertEqual(seen["cwd"], self.home)
        self.assertEqual(seen["rig"], self.env["OPR_RIG_ID"])
        self.assertEqual(seen["args"], "run --instance default")
        with open(self.out + ".child") as handle:
            child = int(handle.read())

        self.assertEqual(self.ctl("start", UNIT).returncode, 0)
        self.assertEqual(self.show()["MainPID"], str(main), "a second start starts nothing")

        result = self.ctl("stop", UNIT)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(gone(main), "the main process survived the stop")
        self.assertTrue(gone(child), "a child in its own session survived the stop")
        props = self.show()
        self.assertEqual((props["ActiveState"], props["MainPID"]), ("inactive", "0"))

    def test_restart_gives_a_new_process(self):
        self.write_unit()
        self.assertEqual(self.ctl("start", UNIT).returncode, 0)
        first = self.show()["MainPID"]
        self.assertEqual(self.ctl("restart", UNIT).returncode, 0)
        second = self.show()["MainPID"]
        self.assertNotIn(second, ("0", first))
        self.assertTrue(gone(int(first)))

    def test_enable_and_disable_follow_the_wants_link(self):
        self.write_unit()
        link = os.path.join(self.home, ".config", "systemd", "user", "default.target.wants", UNIT)
        self.assertEqual(self.show()["UnitFileState"], "disabled")
        self.assertEqual(self.ctl("enable", "--quiet", UNIT).returncode, 0)
        self.assertTrue(os.path.islink(link))
        self.assertEqual(self.show()["UnitFileState"], "enabled")
        self.assertEqual(self.ctl("is-enabled", UNIT).returncode, 0)
        self.assertEqual(self.ctl("disable", "--quiet", UNIT).returncode, 0)
        self.assertFalse(os.path.lexists(link))
        self.assertEqual(self.ctl("is-enabled", UNIT).returncode, 1)

    def test_a_unit_that_dies_is_failed_until_reset(self):
        self.write_unit("#!/bin/bash\nexit 3\n")
        self.assertNotEqual(self.ctl("start", UNIT).returncode, 0)
        self.assertEqual(self.show()["ActiveState"], "failed")
        self.assertEqual(self.ctl("is-failed", UNIT).returncode, 0)
        self.assertEqual(self.ctl("reset-failed", UNIT).returncode, 0)
        self.assertEqual(self.show()["ActiveState"], "inactive")

    def test_a_unit_that_dies_later_is_failed(self):
        self.write_unit("#!/bin/bash\nsleep 1\nexit 1\n")
        self.assertEqual(self.ctl("start", UNIT).returncode, 0)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and self.show()["ActiveState"] == "active":
            time.sleep(0.2)
        # Without a supervisor the exit code is not known; that it ended
        # without a stop is, and that is what systemd calls failed.
        self.assertEqual(self.show()["ActiveState"], "failed")

    def test_what_it_does_not_model_fails(self):
        self.assertNotEqual(self.ctl("show-environment", user=False).returncode, 0)
        self.assertNotEqual(self.ctl("kill", UNIT).returncode, 0)

    def test_every_call_is_recorded(self):
        self.ctl("show-environment")
        with open(self.env["RIG_STUB_LOG"]) as handle:
            self.assertIn("systemctl --user show-environment\n", handle.read())


if __name__ == "__main__":
    unittest.main()
