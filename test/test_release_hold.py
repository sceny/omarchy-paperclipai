#!/usr/bin/env python3
"""dev/release-hold's gate: the status it posts for a pull request or a merge group.

A fake `gh` on PATH records what the script asks GitHub to do, so the decision and
the queue-ref parsing run for real without a network.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "dev" / "release-hold"

FAKE_GH = """#!/bin/sh
printf '%s\\n' "$*" >> "$RELEASE_HOLD_TEST_LOG"
"""

QUEUE_REF = "refs/heads/gh-readonly-queue/develop/pr-160-deadbeef"


def post(held, fix, target, workdir):
    log = Path(workdir) / "calls.log"
    env = {
        "PATH": f"{workdir}:{os.environ['PATH']}",
        "GITHUB_REPOSITORY": "sceny/omarchy-paperclipai",
        "RELEASE_HOLD_TEST_LOG": str(log),
        "RELEASE_HOLD": held,
        "RELEASE_HOLD_FIX": fix,
    }
    subprocess.run(
        [str(SCRIPT), "post", "cafe1234", target],
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    lines = log.read_text().splitlines()
    assert len(lines) == 1, lines
    assert "repos/sceny/omarchy-paperclipai/statuses/cafe1234" in lines[0], lines[0]
    assert "-f context=release-hold" in lines[0], lines[0]
    return "state=success" in lines[0]


def main():
    failures = []
    with tempfile.TemporaryDirectory() as workdir:
        Path(workdir, "gh").write_text(FAKE_GH)
        Path(workdir, "gh").chmod(0o755)
        cases = [
            ("not held passes", ("", "", "160"), True),
            ("held refuses", ("set", "", "160"), False),
            ("held, the named fix passes", ("set", "160", "160"), True),
            ("held, another pull request refused", ("set", "161", "160"), False),
            ("held, the fix is unset refuses", ("set", "", "7"), False),
            ("queued merge of the named fix passes", ("set", "160", QUEUE_REF), True),
            ("queued merge of another pull request refused", ("set", "161", QUEUE_REF), False),
            ("queued merge with no number refused", ("set", "", "refs/heads/gh-readonly-queue/develop/x"), False),
        ]
        for name, (held, fix, target), want in cases:
            got = post(held, fix, target, workdir)
            if got != want:
                failures.append(f"{name}: expected {'success' if want else 'failure'}")
            (Path(workdir) / "calls.log").unlink(missing_ok=True)
    if failures:
        print("\n".join(failures), file=sys.stderr)
        return 1
    print(f"ok: {len(cases)} gate decisions")
    return 0


if __name__ == "__main__":
    sys.exit(main())
