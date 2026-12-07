#!/usr/bin/env python3
"""dev/release-hold: the lock ruleset and the named fix, run against a fake `gh`.

The fake keeps the ruleset, the develop merge queue and the pull requests in a state
file. It refuses an enqueue while the lock is enforced, as GitHub does, and records
each change, so the script runs for real without a network.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "dev" / "release-hold"
SHA = "0123456789abcdef0123456789abcdef01234567"
OTHER = "fedcba9876543210fedcba9876543210fedcba98"

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, subprocess, sys

path = os.environ["RELEASE_HOLD_TEST_STATE"]
state = json.load(open(path))
argv = sys.argv[1:]


def save():
    json.dump(state, open(path, "w"))


def fields(args):
    out = {}
    for i, a in enumerate(args[:-1]):
        if a == "-f":
            k, _, v = args[i + 1].partition("=")
            out[k] = v
    return out


def fail(msg):
    print(msg, file=sys.stderr)
    sys.exit(1)


def emit(text):
    if "--jq" in argv:
        jq = argv[argv.index("--jq") + 1]
        text = subprocess.run(["jq", "-r", jq], input=text, capture_output=True, text=True, check=True).stdout
    print(text, end="")


if argv[:2] == ["api", "graphql"]:
    f = fields(argv)
    if "dequeuePullRequest" in f["query"]:
        number = int(f["id"].removeprefix("PR_"))
        state["log"].append(f"dequeue {number}")
        state["queue"] = [q for q in state["queue"] if q != number]
        save()
        print('{"data": {}}')
    elif "mutation" in f["query"]:
        number = f["id"].removeprefix("PR_")
        if state["enforcement"] == "active":
            fail("Pull request Cannot update this protected ref.")
        state["log"].append(f"enqueue {number} {f['sha']}")
        if state["merge"]:
            state["prs"][number] = "MERGED"
        else:
            state["queue"].append(int(number))
        save()
        print('{"data": {}}')
    elif "__typename" in f["query"]:
        if state["probe_fails"]:
            fail("GraphQL: API rate limit exceeded")
        merge_queue = {"__typename": "MergeQueue"} if state["has_queue"] else None
        emit(json.dumps({"data": {"repository": {"mergeQueue": merge_queue}}}))
    else:
        state["reads"] += 1
        stray = state["stray"]
        if stray and state["reads"] == stray[0]:
            state["queue"].append(stray[1])
        save()
        emit(json.dumps({"data": {"repository": {"mergeQueue": {"entries": {"nodes": [
            {"pullRequest": {"number": q, "id": f"PR_{q}"}} for q in state["queue"]
        ]}}}}}))
    sys.exit(0)

if argv[:2] == ["api", "--paginate"]:
    if state["exists"]:
        print(7)
    sys.exit(0)

if argv[:1] == ["api"] and "-X" in argv:
    method = argv[argv.index("-X") + 1]
    body = json.load(sys.stdin)
    if method == "POST":
        state["exists"] = True
        state["log"].append("POST ruleset " + json.dumps(body, sort_keys=True))
    else:
        state["log"].append(f"PUT enforcement={body['enforcement']}")
    state["enforcement"] = body["enforcement"]
    save()
    sys.exit(0)

if argv[:1] == ["api"] and "/rulesets/" in argv[1]:
    if "--jq" in argv:
        print(state["enforcement"])
    else:
        print(json.dumps({
            "name": "release hold lock: develop",
            "target": "branch",
            "enforcement": state["enforcement"],
            "conditions": {"ref_name": {"include": ["refs/heads/develop"], "exclude": []}},
            "rules": [{"type": "update"}],
            "bypass_actors": [{"actor_id": None, "actor_type": "DeployKey", "bypass_mode": "always"}],
        }))
    sys.exit(0)

if argv[:2] == ["pr", "view"]:
    number = argv[2]
    field = argv[argv.index("--json") + 1]
    if field == "id":
        print(f"PR_{number}")
    elif field == "headRefOid":
        print(state["head"])
    else:
        print(state["prs"].get(number, "OPEN"))
    sys.exit(0)

if argv[:2] == ["pr", "merge"]:
    number = argv[2]
    head = argv[argv.index("--match-head-commit") + 1]
    method = "merge" if "--merge" in argv else "squash"
    state["log"].append(f"merge {number} {head} {method}")
    save()
    if not state["merge"]:
        fail("Pull request is not mergeable")
    state["prs"][number] = "MERGED"
    save()
    sys.exit(0)

fail("fake gh: unexpected " + " ".join(argv))
'''

failures = []
cases = 0


def run(workdir, args, exists=True, enforcement="active", queue=(), merge=True, polls="180", stray=None, has_queue=True, probe_fails=False):
    state = {
        "exists": exists,
        "enforcement": enforcement,
        "queue": list(queue),
        "prs": {},
        "merge": merge,
        "log": [],
        "reads": 0,
        "stray": stray,
        "has_queue": has_queue,
        "probe_fails": probe_fails,
        "head": SHA,
    }
    state_path = Path(workdir, "state.json")
    state_path.write_text(json.dumps(state))
    env = {
        "PATH": f"{workdir}:{os.environ['PATH']}",
        "GITHUB_REPOSITORY": "sceny/omarchy-paperclipai",
        "RELEASE_HOLD_TEST_STATE": str(state_path),
        "RELEASE_HOLD_POLLS": polls,
    }
    done = subprocess.run([str(SCRIPT), *args], env=env, capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr, json.loads(state_path.read_text())


def check(name, ok, detail=""):
    global cases
    cases += 1
    if not ok:
        failures.append(f"{name}: {detail}")


def main():
    with tempfile.TemporaryDirectory() as workdir:
        Path(workdir, "gh").write_text(FAKE_GH)
        Path(workdir, "gh").chmod(0o755)
        Path(workdir, "sleep").write_text("#!/bin/sh\nexit 0\n")
        Path(workdir, "sleep").chmod(0o755)

        rc, out, st = run(workdir, ["install"], exists=False, enforcement="disabled")
        check("install creates the lock", rc == 0 and st["exists"], out)
        check(
            "install creates it disabled, update rule, deploy key bypass",
            any('"type": "update"' in l and "DeployKey" in l for l in st["log"]),
            st["log"],
        )

        rc, out, st = run(workdir, ["install"], exists=True, enforcement="disabled")
        check("install is idempotent", rc == 0 and "exists" in out and not st["log"], out)

        rc, out, st = run(workdir, ["set"], exists=False, enforcement="disabled")
        check("set refuses without the ruleset", rc != 0 and "run dev/release-hold install" in out, out)

        rc, out, st = run(workdir, ["set"], enforcement="disabled")
        check("set enforces the lock", rc == 0 and st["enforcement"] == "active", out)

        rc, out, st = run(workdir, ["lift"], enforcement="active")
        check("lift disables the lock", rc == 0 and st["enforcement"] == "disabled", out)

        rc, out, st = run(workdir, ["fix", "160", SHA], enforcement="disabled")
        check(
            "fix refuses when not held",
            rc != 0 and "not on hold" in out and not st["log"],
            out,
        )

        rc, out, st = run(workdir, ["fix", "160", SHA], enforcement="active", queue=[161])
        check(
            "fix refuses while another pull request is queued",
            rc != 0 and "other pull requests" in out and st["enforcement"] == "active" and not st["log"],
            f"{out} {st['log']}",
        )

        rc, out, st = run(workdir, ["fix", "pr160", SHA], enforcement="active")
        check("fix refuses a non-number", rc != 0 and "usage" in out, out)

        rc, out, st = run(workdir, ["fix", "160"], enforcement="active")
        check(
            "fix refuses without the reviewed sha",
            rc != 0 and "usage" in out and not st["log"] and st["enforcement"] == "active",
            f"{out} {st['log']}",
        )

        rc, out, st = run(workdir, ["fix", "160", OTHER], enforcement="active")
        check(
            "fix refuses a head other than the reviewed one, before it lifts the lock",
            rc != 0 and "reviewed" in out and not st["log"] and st["enforcement"] == "active",
            f"{out} {st['log']}",
        )

        rc, out, st = run(workdir, ["fix", "160", OTHER], enforcement="active", has_queue=False)
        check(
            "without a merge queue, fix refuses a head other than the reviewed one",
            rc != 0 and "reviewed" in out and not st["log"] and st["enforcement"] == "active",
            f"{out} {st['log']}",
        )

        rc, out, st = run(workdir, ["fix", "160", SHA], enforcement="active")
        check(
            "fix lifts, merges the named pull request, enforces again",
            rc == 0
            and st["log"] == ["PUT enforcement=disabled", f"enqueue 160 {SHA}", "PUT enforcement=active"]
            and st["enforcement"] == "active",
            f"{out} {st['log']}",
        )

        rc, out, st = run(workdir, ["fix", "160", SHA], enforcement="active", merge=False, polls="0")
        check(
            "fix enforces again when the pull request does not merge",
            rc != 0
            and "did not merge" in out
            and st["log"] == ["PUT enforcement=disabled", f"enqueue 160 {SHA}", "PUT enforcement=active"]
            and st["enforcement"] == "active",
            f"{out} {st['log']}",
        )

        rc, out, st = run(
            workdir, ["fix", "160", SHA], enforcement="active", merge=False, polls="4", stray=(3, 162)
        )
        check(
            "fix enforces again, dequeues a pull request that enters mid-wait and the named one, and stops",
            rc != 0
            and "#162" in out
            and "merged through the fix" not in out
            and st["log"][:5] == ["PUT enforcement=disabled", f"enqueue 160 {SHA}", "PUT enforcement=active", "dequeue 162", "dequeue 160"]
            and st["queue"] == []
            and st["enforcement"] == "active",
            f"{out} {st['log']} {st['queue']}",
        )

        rc, out, st = run(workdir, ["fix", "160", SHA], enforcement="active", probe_fails=True)
        check(
            "fix stops with the lock still active when the merge queue cannot be read, merging nothing",
            rc != 0
            and "could not read the merge queue" in out
            and st["log"] == []
            and st["prs"] == {}
            and st["enforcement"] == "active",
            f"{out} {st['log']}",
        )

        rc, out, st = run(workdir, ["fix", "160", SHA], enforcement="active", has_queue=False)
        check(
            "without a merge queue, fix merges the pull request at its head, then enforces again",
            rc == 0
            and st["log"] == ["PUT enforcement=disabled", f"merge 160 {SHA} squash", "PUT enforcement=active"]
            and st["prs"] == {"160": "MERGED"}
            and st["enforcement"] == "active"
            and "merged through the fix" in out,
            f"{out} {st['log']}",
        )

        rc, out, st = run(workdir, ["fix", "160", SHA], enforcement="active", has_queue=False, merge=False)
        check(
            "without a merge queue, a refused merge enforces again",
            rc != 0
            and st["log"] == ["PUT enforcement=disabled", f"merge 160 {SHA} squash", "PUT enforcement=active"]
            and st["enforcement"] == "active",
            f"{out} {st['log']}",
        )

        rc, out, st = run(workdir, ["fix", "160", SHA, "--merge"], enforcement="active", has_queue=False)
        check(
            "fix --merge merges with a merge commit, then enforces again",
            rc == 0
            and st["log"] == ["PUT enforcement=disabled", f"merge 160 {SHA} merge", "PUT enforcement=active"]
            and st["prs"] == {"160": "MERGED"}
            and st["enforcement"] == "active",
            f"{out} {st['log']}",
        )

        rc, out, st = run(workdir, ["fix", "160", SHA, "--squash"], enforcement="active", has_queue=False)
        check(
            "fix refuses an unknown flag before any change",
            rc != 0 and "usage" in out and not st["log"] and st["enforcement"] == "active",
            f"{out} {st['log']}",
        )

        rc, out, st = run(workdir, ["fix", "160", SHA, "--merge"], enforcement="active")
        check(
            "fix --merge refuses a merge queue, which sets the method, before any change",
            rc != 0 and "merge queue" in out and not st["log"] and st["enforcement"] == "active",
            f"{out} {st['log']}",
        )

        rc, out, st = run(workdir, ["status"], enforcement="active", queue=[7])
        check("status shows the lock and the queue", rc == 0 and "lock active" in out and "7" in out, out)

    if failures:
        print("\n".join(failures), file=sys.stderr)
        return 1
    print(f"ok: {cases} lock cases")
    return 0


if __name__ == "__main__":
    sys.exit(main())
