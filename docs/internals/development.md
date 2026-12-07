[Paperclip](../../README.md) › Internals › Development

# Development

Read [AGENTS.md](../../AGENTS.md) first: the rules the plugin is built to, and
the steps for changes and releases.

## The sandbox

All development and testing happens in `dev/sandbox`, a rootless podman container
with no home, no credentials, no network and no host socket (`dev/sandbox` is in
[sceny/omarchy-devices](https://github.com/sceny/omarchy-devices), where
`docs/internals/development.md` describes it). This repository has an image of
its own, with Hyprland, Quickshell, Omarchy's shell, the Paperclip CLI and
Postgres, and nothing of Android. The rig runs only inside it. Run `dev/sandbox`
from a Devices checkout; two modes:

```sh
# Your own working tree: one container kept until `dev stop` or its TTL.
dev/sandbox dev start --repo sceny/omarchy-paperclipai    # prints the session id
dev/sandbox dev sync --tree <this checkout>               # tracked files in; `git add` a new file first
dev/sandbox dev exec -- bash test/run_all.sh              # the unit checks
dev/sandbox dev rig selftest                              # the rig's lease and reap logic
dev/sandbox dev up                                        # the rig, hidden (a few minutes)
dev/sandbox dev rig check                                 # every check against it
dev/sandbox dev rig seed                                  # rows to look at
dev/sandbox dev shot NAME                                 # a screenshot of the rig
dev/sandbox dev pull --out DIR                            # screenshots out, as data
dev/sandbox dev --session <id> stop && dev/sandbox verify-clean

# One exact commit (40 hex): read-only, one container per unit, deleted after.
dev/sandbox run sceny/omarchy-paperclipai <sha>           # pc-tests, pc-selftest, qml-parse, manifest, rig-ci
dev/sandbox run sceny/omarchy-paperclipai <sha> --steps tests
dev/sandbox run sceny/omarchy-paperclipai <sha> --steps script --script qa.sh   # your script, with the rig up
```

With more than one session, `--session ID` goes before the verb; `--timeout S`
(default 600) goes there too. This repository's rig has no `record` verb. Panel
QA's regression and the cold install run as `run ... --steps script`
(`docs/internals/releasing.md`).

The rig (`README.md`, *Testing the plugin*) runs only inside the sandbox. A
session ends with `dev stop` or its TTL, and `dev/sandbox verify-clean` proves
nothing is left. The owner looks at screenshots and recordings, never at a live
rig.

Contributor code goes through `dev/sandbox run` only, after the owner's go for
that head (`AGENTS.md`, rule 9); never `dev`, never the host.

## A long run from an agent session

A command an agent starts from a heartbeat stops when that heartbeat's session
ends, and anything chained after it (`; echo $? > exit.txt`) stops with it, so
the run leaves no exit record. `setsid` outlives the heartbeat but stays in the
Paperclip service's cgroup: a restart of Paperclip kills it, again with no
record. So a full `dev/regression` started by an agent runs as a transient
systemd user unit, outside that cgroup, and systemd writes `exit.txt` however
the run ends.

This shape and nothing else (any other command in a hand-made unit needs the
owner's approval first): `systemd-run --user --collect`, slice
`sandbox.slice`, unit `plugin-regression-<sha7>`, the real `HOME`, `--out`
under `~/.local/state/<task>/regression-<sha7>/`. No `enable`, no unit file on
disk, no change to the slice or to the Paperclip service. Run it from a
`sceny/omarchy-devices` checkout:

```sh
sha=<full 40-hex candidate SHA>; sha7=${sha:0:7}; task=<task id, lower case>
unit=plugin-regression-$sha7
home=$(getent passwd "$(id -u)" | cut -d: -f6)   # the real HOME, not the session's
ev=$home/.local/state/$task/regression-$sha7
export XDG_RUNTIME_DIR=/run/user/$(id -u)
if systemctl --user is-active --quiet "$unit"; then echo "$unit is running"; else
  mkdir -p "$ev" && rm -f "$ev/exit.txt" "$ev/regression.stdout"
  systemd-run --user --collect --unit="$unit" --slice=sandbox.slice \
    --working-directory="$PWD" --setenv=HOME="$home" \
    -p StandardOutput=append:"$ev/regression.stdout" \
    -p StandardError=append:"$ev/regression.stdout" \
    -p ExecStopPost="/bin/sh -c '{ env | sed -n s/^SERVICE_RESULT=/result=/p; env | sed -n s/^EXIT_CODE=/code=/p; env | sed -n s/^EXIT_STATUS=/status=/p; } | xargs > $ev/exit.txt'" \
    "$PWD/dev/regression" "$sha" --repo sceny/omarchy-paperclipai --out "$ev"
fi
```

- One run per SHA: while `systemctl --user is-active plugin-regression-<sha7>`
  says `active`, do not start a second. `systemctl --user status` on it shows
  the run; `--collect` removes the unit when it ends.
- The unit gets the user manager's environment, not the session's: `gh`
  answers from the owner's own login, and no token of the session reaches it.
- `exit.txt` reads `result=success code=exited status=0` for PASS; `status=1`
  is FAIL and `status=2` NOT PASS (`docs/internals/releasing.md`, *Regression
  in the rig*). Any other `result` (`signal`, `timeout`, ...) is a run that
  did not finish. **No `exit.txt` once the unit is gone (a reboot, a power
  loss) is a failed run, never a pass.**
- The `ExecStopPost` line holds no `$` and no `%`: systemd reads both in a
  command line itself, and the line written with `$$` wrote `result=success`
  under systemd 262.1 and the shell's PID under 262.2. `env | sed` reads the values without either character
  (`test/test_regression_recipe.py`). An `exit.txt` with no `result=` is a
  failed run.
- After it ends, `dev/sandbox verify-clean`, as after every session.
