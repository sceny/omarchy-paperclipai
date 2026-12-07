"""The exit record of a long regression started as a systemd user unit.

    python3 test/test_regression_recipe.py

`docs/internals/development.md`, *A long run from an agent session*, starts
`dev/regression` with `systemd-run`, and its `ExecStopPost` writes `exit.txt`.
systemd reads `$` and `%` in a command line itself before the shell sees it.
The first recipe wrote `$$SERVICE_RESULT` for the shell: under systemd 262.1
`exit.txt` read `result=success code=exited status=0`, under 262.2 the shell
got `$$` and wrote its own PID. So the line holds neither character once the
caller's shell has put in the path (`$ev`), and it still writes the record.
"""

import os
import re
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOC = os.path.join(ROOT, "docs", "internals", "development.md")


def exec_stop_post():
    with open(DOC, encoding="utf-8") as f:
        lines = [l for l in f if "-p ExecStopPost=" in l]
    if len(lines) != 1:
        raise AssertionError(f"expected one ExecStopPost line, found {len(lines)}")
    m = re.search(r'-p ExecStopPost="(.*)"\s*\\?\s*$', lines[0])
    if not m:
        raise AssertionError(f"ExecStopPost line not in the expected shape: {lines[0]!r}")
    return m.group(1)


class ExecStopPostTest(unittest.TestCase):
    def test_no_dollar_or_percent_reaches_systemd(self):
        # `$ev` is the caller's shell variable, expanded before systemd-run.
        line = exec_stop_post().replace("$ev", "/state")
        self.assertNotIn("$", line)
        self.assertNotIn("%", line)

    def test_writes_the_record(self):
        line = exec_stop_post()
        script = re.fullmatch(r"/bin/sh -c '(.*)'", line).group(1)
        cases = [
            ({"SERVICE_RESULT": "success", "EXIT_CODE": "exited", "EXIT_STATUS": "0"},
             "result=success code=exited status=0"),
            ({"SERVICE_RESULT": "signal", "EXIT_CODE": "killed", "EXIT_STATUS": "TERM"},
             "result=signal code=killed status=TERM"),
            ({"SERVICE_RESULT": "resources"}, "result=resources"),
        ]
        for env, want in cases:
            with tempfile.TemporaryDirectory() as ev:
                run_env = {"PATH": "/usr/bin:/bin", **env}
                subprocess.run(["/bin/sh", "-c", script.replace("$ev", ev)],
                               env=run_env, check=True)
                with open(os.path.join(ev, "exit.txt"), encoding="utf-8") as f:
                    self.assertEqual(f.read(), want + "\n")


if __name__ == "__main__":
    unittest.main()
