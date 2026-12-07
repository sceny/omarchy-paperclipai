# Paperclip for Omarchy (`sceny.paperclipai`)

A bar widget for the Omarchy shell that shows what your Paperclip agents are
doing and what is waiting for you, plus helper scripts that keep a Paperclip
instance running.

Made by Sceny. Join the [Moreably Learn beta](https://sceny.github.io/?from=paperclip#beta): a study app whose memory links fade as you learn.

## Install

```sh
omarchy plugin add https://github.com/sceny/omarchy-paperclipai --yes
omarchy plugin enable sceny.paperclipai right
```

Upgrade: `omarchy plugin remove sceny.paperclipai --yes`, then add it again.
Disable keeps the files; remove deletes them. Both survive being run twice.

The shell side lives in `bin/`: `omarchy-paperclip-status`, `-service`,
`-setup`, `-doctor`, `-open`, `-webapp`, `-agent`, `-inbox` and `-skills`.

## Following `develop` (maintainers)

`omarchy plugin update` fetches the default branch, `main`, so it never brings
merged work from `develop`. The owner's installs of `sceny.devices` and
`sceny.paperclipai` are git checkouts on `develop`, and a user timer keeps them
there with no agent run:

```sh
dev/follow-develop install     # copies the script to ~/.local/share/sceny-plugins/
                               # and enables sceny-plugins-follow-develop.timer
dev/follow-develop status      # next run, last log lines
dev/follow-develop uninstall   # timer and script gone
```

Every 5 minutes (and 2 minutes after login) it fetches `origin/develop` for
each plugin, fast-forwards the install, runs `omarchy-plugin-validate`, rolls
back if that fails, and restarts the shell (`omarchy-restart-shell`) once if
anything changed. A rescan is not enough: `rescanPlugins` finds added and
removed plugins but does not reload the QML of one that is already loaded, so
the files were new and the screen stayed old (SCE-441). When nothing changed it
does not restart. When the session is locked the restart is refused; the pass
logs `restart-deferred` and tries again on the next run. So a merge into
`develop` is live within about five minutes, and running it needs no manual
step. After a change to `dev/follow-develop` itself, run
`dev/follow-develop install` again: the timer runs the copy in
`~/.local/share/sceny-plugins/`. The record is one JSON
line per plugin per pass in `~/.local/state/sceny-plugins/follow-develop.jsonl`,
also in `journalctl --user -u sceny-plugins-follow-develop`.

- It only moves a checkout that is clean and on the branch it follows. A
  feature branch, local changes, a symlink (`sceny.diction`) or a non-git copy
  is left alone and logged as `skipped`. Other plugins are not in its list
  (`FOLLOW_PLUGINS`).
- An entry in `FOLLOW_PLUGINS` is `id` or `id:branch`. A plain id follows
  `FOLLOW_BRANCH` (`develop`); `id:branch` follows that branch. A repo with no
  `develop` is named with its branch: `jca.gha-runners:master` keeps the runner
  panel on `master` of `sceny/omarchy-gha-runners`, so no one runs
  `omarchy plugin update` for it.
- **Never leave an install on a feature branch for a live check.** The timer
  skips it, so it silently stops following. Use the sandbox's rig.
- A pass that cannot fast-forward or fails validation exits non-zero, so
  `systemctl --user --failed` shows it.
- `test/test_follow_develop.sh` tests it against throwaway repos.

## Tokens

An instance outside local trusted mode wants a board token: put it in
`$PAPERCLIP_OMARCHY_TOKEN`, or in `~/.local/state/omarchy/paperclipai/token`.

Create the file so that only you can read it, without the token ever being in a
command line:

```sh
mkdir -p -m 700 ~/.local/state/omarchy/paperclipai
install -m 600 /dev/stdin ~/.local/state/omarchy/paperclipai/token
# paste the token, press Enter, then Ctrl-D
```

A token file that group or others can read (`mode & 0o077`) is not used: the
probe reports `token file is readable by others; chmod 600 it`, and an instance
that wants a token shows as needing one. Fix it with
`chmod 600 ~/.local/state/omarchy/paperclipai/token`.

The probe, the writer and the scripts (service, setup, doctor, web app) send
nothing, token or not, except where it is safe:

- to a loopback address (`127.0.0.0/8`, `::1`, `localhost`) whose listening
  socket belongs to your user, read from `/proc/net/tcp` and `tcp6`. If another
  user's program holds the port, no request is sent (no read, no write, no
  icon fetch) and the bar says `untrusted-listener`. A Paperclip run by another
  user, or by Docker's root proxy, shows up this way: run it as yourself, or
  use an `https` base;
- to an `https` base;
- never to plain `http` on another host.

A redirect is never followed, and an answer over 4 MiB is an error.

## Start and stop from the panel

The row under the panel's title says whether Paperclip is running, and offers
the one thing that fits. It is read from the probe, so a start or stop made
outside the panel (`systemctl --user`, a terminal) shows within a poll.

| Row says | Offered | What runs |
| --- | --- | --- |
| Running (background service) | `stop`, key `v` | `omarchy-paperclip-service stop` |
| Running (started in a terminal) | nothing: close that terminal | |
| Stopped | `start`, key `v`, or the *Start Paperclip* card | `omarchy-paperclip-service start` |
| Running, though you stopped it | `stop`, key `v`, or the *Keep it running* card | `omarchy-paperclip-service stop` or `start` |
| Starting, Stopping | nothing while it moves | |

- **Stop asks once when agents are at work.** The first press names how many
  and turns the button into *press again*; the second, within six seconds,
  stops it. An idle instance stops at the first press.
- **A stop is yours, and it lasts.** A stop you chose is a state, not a
  problem: the mark is dimmed and still, with no badge, no toast and no
  polling. It survives plugin reloads, shell restarts (the one `omarchy update`
  does), logout and reboot; only a Start ends it. *Keep Paperclip running*
  (`autoStart`) never starts it meanwhile, on any screen: the bar builds one
  copy of the plugin per screen, and all copies share one marker,
  `stopped-by-user` in `$XDG_STATE_HOME/omarchy/paperclipai`.
  `omarchy-paperclip-service stop` writes it and disables
  `paperclipai.service`, so login does not start it either; `start`,
  `restart` and `install` remove it and enable the unit again.
- **While stopped, the plugin only looks every five minutes**, for a server
  that runs when it should not. Started anyway (from a terminal, by another
  program), the mark turns urgent and the panel offers *Keep it running*
  (ends the stop) next to Stop. A Paperclip that should run and does not (a
  crash, a failed start) is the other fault, and `autoStart` starts it.
- **A stop from a terminal counts too.** `systemctl --user stop paperclipai`
  and `paperclipai service stop` are recognised when the plugin sees the
  instance answering and then the unit cleanly inactive; it writes the same
  marker and disables the unit. A unit that is *failed* is a crash, and
  `autoStart` starts it. The plugin cannot see a stop made while the shell was
  not running, or a stop between two polls of an instance it never saw
  answering: stop it from the panel, or turn *Keep Paperclip running* Off.
- **Only one start runs at a time.** `autoStart` goes through
  `omarchy-paperclip-service autostart`, which takes a lock in the state
  directory and allows one attempt per ten minutes for the whole shell, not per
  screen. A Start from the panel waits for a start in progress, then finds
  Paperclip answering.
- A refusal (no background service installed, the script failed) is the
  script's own sentence in the panel's subtitle.
- From a script: `omarchy-shell paperclip serviceState`, `startService`,
  `stopService` (answers `confirm` for the first press with agents at work),
  `toggleService`.

## Snooze and focus

Four states, shown in the panel's strip and on the bar icon (a zzz replaces the
bubble and the buttons go away). The strip is hidden while awake.

| State | How you get there | Toasts | Icon |
| --- | --- | --- | --- |
| Awake | default | yes | bubble |
| Snoozed by the plugin | `z` (1 hour) or `Z` / Shift+click (until 09:00) | no | zzz |
| Snoozed by Omarchy | Omarchy's Do Not Disturb is on | no (Omarchy keeps them in its history) | zzz |
| Focus | `p`, only while Omarchy is snoozed | yes, they bypass Omarchy's snooze | normal |

- A plugin snooze wins over focus. Focus only lifts Omarchy's snooze, and ends
  when Omarchy wakes, after four hours at most.
- A timed snooze ends by itself, with one toast. It never replays the backlog,
  and the panel still lists everything while you sleep.
- State lives in `$PAPERCLIP_STATE_DIR/snooze.json` (read and written by
  `bin/omarchy-paperclip-snooze get|set`). An unreadable file means awake.
- Omarchy's Do Not Disturb is polled every 3 seconds with
  `omarchy-shell notifications dndState`, because a third-party bar widget is
  not given the shell's notification service.
- Focus toasts are sent under Omarchy's `omarchy-action` app name, the only one
  Do Not Disturb lets through. Omarchy does not keep those in its history.
- "Desktop notifications" at Needs-me (the default) toasts only a decision
  that waits for you: an approval, a question or confirmation from an agent, a
  join request. Everything also toasts reviews, blockers, failed runs, the
  instance stopping or starting, and agents picking up work.
- A row snoozed in Paperclip (or with `S` in the panel) is not listed, counted
  or toasted until its snooze ends; then it toasts once, like a new row. The
  `All` inbox filter (`f`) adds only the rows you cleared, which never toast
  and are not in the count.
- To see the bubble but get no desktop toasts, set "Desktop notifications" to Off.
- From a script: `omarchy-shell paperclip snooze`, `snoozeUntilMorning`, `focus`.

## Paperclip skills

The plugin ships the Paperclip agent skills (`paperclip`, `paperclip-board`,
`paperclip-converting-plans-to-tasks`, `paperclip-create-agent`,
`para-memory-files`), copied unchanged from
[paperclipai/paperclip](https://github.com/paperclipai/paperclip) (MIT). The
commit is in `skills/upstream.list`.

- **On your machine:** setup runs `omarchy-paperclip-skills install`, which
  copies them into `~/.claude/skills` and `~/.agents/skills`. A skill directory
  the plugin did not create is left alone. `status` shows what is installed;
  `remove` takes back only what the plugin put there. Skip it with
  `omarchy-paperclip-setup --no-skills`.
- **In this repo:** `.claude/skills/` links to the same files, so an agent
  working on the plugin decides with the same Paperclip rules it installs.
- **Doctor session:** gets them too, next to `paperclip-doctor`
  (see `skills/README.md`).
- **Refresh:** `dev/sync-skills [path-to-paperclip-checkout]`, then review the
  diff.

## Testing the plugin

All testing runs in `dev/sandbox`, a rootless podman container with no home,
no credentials, no network and no host socket; the rig runs only inside it.
The commands for your own tree and for one exact commit are in
[`docs/internals/development.md`](docs/internals/development.md).

`dev/rig` tests the plugin end to end without touching your desktop or your
Paperclip instance. Its verbs below are the ones `dev rig` passes on inside the
session; written as `dev/rig <verb>`, they run in the sandbox as `dev/sandbox dev
rig <verb>`.

```sh
dev/rig ci                     # up, run every check, tear down, verify. One command.

dev/rig up                     # bring the rig up and leave it running
dev/rig check                  # run the checks against the running rig
dev/rig install                # add and enable the plugin on the bar (for a panel by hand)
dev/rig install --tree DIR     # install DIR's package instead: a release to upgrade from
dev/rig upgrade                # the checkout as the package's next commit, then `omarchy plugin update`
dev/rig screenshot shot.png    # capture the nested shell
dev/rig seed                   # inbox rows of each kind, and two live worker runs
dev/rig restart-shell          # restart only the nested shell; needed after a .js change
dev/rig service-mode           # stop the rig's own instance, for the plugin to install it as a service
dev/rig exec -- omarchy plugin list    # run any command inside the sandbox
dev/rig logs shell             # shell | compositor | instance | keeper | stubs | units
dev/rig status                 # what is running, and where
dev/rig down                   # tear it down and prove nothing is left

dev/rig ps                     # every rig: owner, age, time left
dev/rig reap                   # end every rig whose owner is gone or whose TTL is up
dev/rig selftest               # test the lease, keeper, ps, reap and the seed's lookups; needs no compositor
```

`ci` writes its evidence (one log per check, plus `nested-shell.png`) to
`.rig-evidence/` and exits non-zero if any check or the teardown proof fails.
Every start of the throwaway instance adds its times to `instance-timing.log`
there (start sent, Postgres accepting connections, first health answer, and
the stops). A start with no health answer within `RIG_PC_HEALTH_SECS` (180) or
an instance that exits adds `instance-start-failed/`: the instance and Postgres
log, the machine's load and pressure, and the busiest processes. A failed `up`
under `ci` keeps all of it in `up-failed/`.

For a busy panel by hand, run `up`, then `install` (`up` does not put the plugin
on the bar), then `seed`, then the screenshot or the panel check. `check`
restarts the throwaway instance, which ends the worker runs `seed` started; a
`seed` after a `check` starts them again, and the plugin stays installed.
`check` needs a rig where the plugin is not installed (its cold-install step),
so run it on a rig of its own, not after `install`. Run the nested shell's
commands through `dev/rig exec`, for example
`dev/rig exec -- omarchy-shell paperclip status`. A bare `omarchy-shell` in your
own terminal does not have the rig's environment and prints `OMARCHY_PATH is not
set`.

The sandbox has no systemd, so `systemctl` in the rig is the rig's own user
manager (`dev/rig.d/systemctl-user.py`): units from the rig's HOME, state in its
runtime dir, every process it starts ended with the rig. It runs the unit the
Paperclip CLI writes, with its environment and working directory; it does not
restart a unit that dies (`Restart=`), wait for `Type=notify` readiness, or keep
a journal (`dev/rig logs units` has the output). For the background-service
rows (Start, Stop, *Keep Paperclip running*), run `up`, `install`, then
`service-mode`, which stops the rig's own foreground instance, then
`dev/rig exec -- bin/omarchy-paperclip-service install`: the instance is then
`paperclipai.service`, as on a desktop with the service installed. `check`
expects the rig's own instance, so it runs on a rig of its own.

### Hidden by default

`up`, `ci`, `check`, `seed` and `screenshot` never put a window on your
workspaces, never move or retile your windows and never take focus. The rig's
Hyprland runs as the only client of a private, headless `labwc`
(`WLR_BACKENDS=headless`, one 1280x720 output, no input devices, private
`XDG_RUNTIME_DIR`), so there is no output of yours for it to appear on. The
rig's output is always 1280x720. `grim` and the shell's IPC talk to the rig's own sockets, so screenshots and
driving the shell work the same way. Every `up`, `down` and `check` snapshots
your session (`hyprctl clients`, `workspaces`, `activeworkspace`, `activewindow`,
read-only) before and after and prints whether anything changed.

`labwc` and `wtype` are in the sandbox's image. Without them the rig stops and says so. It does not fall back to a
window on your desktop or to the DRM backend, which would take your GPU and
input devices. `RIG_RENDER_NODE` picks the render node (default: the first
`/dev/dri/renderD*` whose Mesa EGL initialises).

Start-up note: Hyprland's nested backend sometimes loses a race against the
parent on its first frame (the parent drops it, or it never draws). The rig
wakes the parent with a virtual key press (`wtype`, on the rig's private socket
only), checks that a frame can be captured, and starts the compositor again if
not, up to 20 times, so `up` can take a few extra seconds. A failed `up` keeps
its logs in `$RIG_TMP_ROOT/last-failed-up` (under `ci`, also in `up-failed/` of its evidence).


### Owner, lease and no zombies

Every rig has one owner, a process named by pid and start time, and a TTL (time
to live): 90 minutes for `up`, 30 for `ci`, changed with `--ttl SECONDS`. The
owner defaults to the nearest ancestor of `dev/rig` that is not a wrapper (an
agent run, or your login shell); `--owner PID` or `RIG_OWNER_PID` names another,
`--owner none` leaves the TTL as the only limit, and `dev/rig adopt` hands a
running rig to a new owner with a fresh TTL.

When the owner ends, crashes or is killed with `kill -9`, or the TTL is up, the
whole rig goes: compositor, `labwc`, shell, Paperclip instance, Postgres and the
temp and runtime directories. Three things enforce it, so one failing is not a
leak:

- A **keeper**, a small detached process per rig, checks the lease every 2 seconds
  and tears the rig down.
- **`dev/rig reap`** does the same sweep by hand (`--dry-run` only lists), also
  for processes that carry a rig's tag after its directory is gone.
- **`dev/rig up`** reaps dead rigs before it starts a new one.

Every process a rig starts has `OPR_RIG_ID=<rig id>` in its environment, so
teardown finds daemons too (the embedded Postgres, a server that outlived its
parent) by what they are, not by name. `dev/rig ps` shows each rig with owner,
age and time left, and flags leaked processes; `--json` is for scripts.

Two rigs at once share nothing: separate session and runtime directories,
sockets, process tags and ports (reserved under a lock, each rig excluding the
other's). One owner can have one rig; give a second its own `--owner`. The
registry is `/tmp/omarchy-plugin-rig-<uid>` (not `$TMPDIR`, so `ps` and `reap`
see every run's rigs).

### What it isolates

| What                | How                                                                                         |
| ------------------- | ------------------------------------------------------------------------------------------- |
| Desktop             | The shell under test runs in its own Hyprland with its own private `XDG_RUNTIME_DIR` (`/tmp/opr.<tag>`, mode 0700, never under `/run/user`). The host Hyprland, bar and shell are never restarted or reconfigured. |
| Config and data     | Throwaway `HOME` and `XDG_*` under the rig's session directory. The plugin is installed into that, never into `~/.config`. |
| Paperclip           | A separate instance directory, HTTP port and Postgres port, created and destroyed by the rig. The ports of the default instance are refused. |
| systemd, D-Bus      | A session bus of its own (a private socket in the rig's runtime dir, no services, no systemd), never yours. The plugin cannot reach your user units, and the nested shell can own the notification name, so a toast is a real one. |
| Browser and terminal | Recording stubs. A check asserts the URL the plugin computed; it never launches Brave.      |
| Seat and input      | `LIBSEAT_BACKEND=seatd` with no socket: the compositor cannot take your session, GPU or keyboard. |

The rig refuses to start, or stops, if a guard fails: sandbox `HOME` outside the
registry, the host runtime dir or anything inside it, the host plugin
directory, a forbidden port, a `WAYLAND_DISPLAY` socket that is not in the rig's
runtime dir, or an Omarchy shell that is not the one the rig started. Every run
also checks that the host config, host shell, host Paperclip data and the
state of your session are untouched.

### What it checks

Manifest validation; the lease; the shell services (`omarchy.idle` and
`omarchy.lock` stay off); cold install from an empty config; a repeat install
(refused, files intact); enable; a screenshot of the nested shell; that
nothing is mapped on the host; every `bin/` script with the instance up and with
it down; disable (twice); enable again; remove (twice); reinstall after remove;
enable after reinstall.

`omarchy plugin add` and `remove` return once the shell has been asked to
rescan. For a moment after that `omarchy plugin enable` can answer
"omarchy-shell is not responding" or "plugin ... is not known". The enable
checks retry only on those two answers, for at most 30 seconds, and the number
of attempts is recorded in the check's log. Any other failure fails at once.

### Working in a running rig

- **After a `.js` change, run `dev/rig restart-shell`.** Quickshell reloads QML
  on its own but keeps the JS modules it has already imported. `restart-shell`
  stops and starts only the nested shell: the compositor, the Paperclip
  instance, the installed plugin and its bar placement stay as they are.
- **The nested shell never locks itself.** The sandbox's `shell.json` ships
  with `omarchy.idle` and `omarchy.lock` disabled; left on, the idle timer would
  lock the session after 5 minutes and the lock screen would cover the window.
  `dev/rig check` asserts both stay disabled (`RIG_SHELL_DISABLED_PLUGINS` in
  `dev/rig.d/lib.sh`).
- **`dev/rig screenshot` does not need a window.** It captures the rig's own
  output. If `grim` gets no frame, it stops after 15 seconds (`RIG_GRIM_TIMEOUT`)
  and says so. The rig never switches your workspaces.
- **`dev/rig seed` fills the inbox.** It adds a company "Rig Co" to the
  throwaway instance with a failing agent and tasks, so the attention feed has
  one row each of `failed_run`, `review`, `issue_thread_interaction` and
  `blocker_attention` (plus the `agent_error_alert` and `recovery_action` rows
  a failed agent brings), then reads the feed back and fails if a kind is
  missing. It is safe to run twice. Everything goes through the instance's API
  except one row: the inbox lists a failed run only after a `Bounded retry
  exhausted` lifecycle event, which the server writes after a long retry
  schedule, so the helper inserts that one event into the rig's own Postgres.
  It refuses to run if the instance is not the rig's.

### Core dumps and the compositor

A throwaway Hyprland that fails to start does not exit: it aborts (`SIGABRT`).
It does that when `XDG_RUNTIME_DIR` is not set, and when it has no usable
parent to nest in. On a host with `systemd-coredump` that is a core dump and a
crash notice on your desktop. The rig therefore:

- **Switches cores off.** The core limit is exactly 1 byte (`prlimit
  --core=1:1`). `ulimit -c 0` is not enough: when `core_pattern` is a pipe (the
  default on Arch) the kernel ignores a limit of 0 and still runs the handler;
  only 1 makes it refuse the pipe. Do not run `ulimit -c 0` before the rig: it
  lowers the hard limit so `prlimit` can no longer set 1 (the rig warns and goes
  on, but the abort is then still logged).
- **Uses a private runtime dir.** Every Hyprland gets `XDG_RUNTIME_DIR=/tmp/opr.<tag>`
  (0700; short because of the 108-byte socket path limit; `RIG_RUNTIME_ROOT`
  moves the root). The rig refuses `/run/user/*` and your own dir.
- **Checks before launch.** Before any `Hyprland` call: `XDG_RUNTIME_DIR` is set,
  absolute, yours, mode 0700 and not the host's; `HOME` is not your home;
  cores are off. A failed check is an ordinary rig error, not an abort.
- **Reads the version with `pacman -Q hyprland`** (`dev/rig status` shows it).
  Never run `Hyprland --version` by hand: it initialises the compositor.

For an ad-hoc command that needs the same safety, use
`dev/rig probe -- <command...>`: a throwaway `HOME` and `XDG_*` dirs under
`/tmp/opr-p.*`, cores off, no host display or session bus, removed afterwards.
`Hyprland` is allowed only with `--verify-config`, `--help` or `-h`.

To prove a change crashed nothing: `coredumpctl list /usr/bin/Hyprland --since
<start time>` must say "No coredumps found."

### Teardown

`dev/rig down` stops the Paperclip instance, the shell, the compositor and
`labwc`, ends anything else that carries the rig's tag, deletes the session and
runtime directories, then proves it: the directories are gone, the Paperclip
HTTP and Postgres ports are free, the recorded PIDs are gone, no process carries
the tag or references the session tree, and no rig systemd units exist. It then
prints your session's `hyprctl` snapshot next to the one from before `up`.
`dev/rig verify-clean` repeats the proof for every rig. A failed `up` tears down
whatever it started; so does `ci`.

### CI

`dev/rig ci` runs the rig hidden, so it works on a headless runner as well as under a
desktop session. A CI runner needs `labwc` and `wtype` in its image; the sandbox has them. `ci` owns its rig: if the job is killed, the keeper ends the rig
within seconds, and the TTL (30 minutes) is the backstop.

### Pointing the rig at another plugin

Copy the whole `dev/` directory into the other plugin repo and edit
`dev/rig.conf`. It is the only file that changes:

- `RIG_PLUGIN_ID`: the id in that plugin's `manifest.json`.
- `RIG_PLUGIN_SRC`: where the plugin source is, relative to `dev/`.
- `RIG_BAR_SECTION`: `left`, `center` or `right`.
- `RIG_PACKAGE_PATHS`: what a release ships; the rig builds its install repo from this, so `dev/` stays out.
- `RIG_NEEDS_PAPERCLIP`: `0` for a plugin that never talks to Paperclip (no throwaway instance is started).
- `RIG_SMOKE_COMMANDS` and `RIG_SMOKE_COMMANDS_DOWN`: the plugin commands to run, as `<script> <args...>`.

### What the rig does not judge

It proves install, enable, disable, remove, script behaviour and that the shell
loads the plugin. How the panel looks and behaves is Panel QA's call: bring the
rig up with `dev/sandbox dev up`, take screenshots with `dev/sandbox dev shot`,
and read them with `dev/sandbox dev pull`. The owner looks at those, never at a live rig.
