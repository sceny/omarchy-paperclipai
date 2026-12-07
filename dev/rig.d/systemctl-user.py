#!/usr/bin/env python3
"""The rig's `systemctl --user`: a user manager for the rig alone.

The sandbox has no systemd (its cgroup tree is read-only, so `systemd --user`
cannot start), and without one the plugin's background-service path has
nothing to install, start or stop. This stands in for the user manager, inside
the rig only: `rig_write_stubs` puts it first on the rig's PATH as `systemctl`.

What it models, from the unit files under $XDG_CONFIG_HOME/systemd/user:
  show-environment          the probe the Paperclip CLI uses to call systemd usable
  show UNIT [--property]    LoadState, ActiveState, SubState, UnitFileState,
                            Result, MainPID, ExecMainStatus, NRestarts
  start, stop, restart      ExecStart run in a session of its own with the unit's
                            Environment= and WorkingDirectory=; a stop ends every
                            process the unit started (systemd's cgroup), TERM
                            first, KILL after TimeoutStopSec
  enable, disable [--now]   the default.target.wants symlink, as systemd makes it
  is-active, is-enabled, is-failed, status, reset-failed, daemon-reload,
  list-units, list-unit-files

What it does not: Restart= (a unit that dies stays failed), Type=notify's
readiness (a start returns once the process is running), timers, sockets, the
journal (a unit's output goes to its log file, `dev/rig logs units`), and the
system manager (`systemctl` without --user fails). A verb it does not model
fails with a sentence rather than pretending.

State lives in RIG_SYSTEMD_STATE (the rig's runtime dir), never in the owner's
session: it is the rig's private manager, ended with the rig. Every process a
unit starts carries the rig's tag (OPR_RIG_ID), so teardown and `reap` end it.
"""

import fcntl
import json
import os
import shlex
import signal
import subprocess
import sys
import time

PROPERTIES = ["LoadState", "ActiveState", "SubState", "UnitFileState", "Result",
              "MainPID", "ExecMainStatus", "NRestarts"]
# What a unit inherits from the manager. Under systemd that is the login's
# environment; in the rig it is the rig's own, which is the same for every
# rig command.
MANAGER_ENV = ["HOME", "USER", "LOGNAME", "PATH", "LANG", "XDG_RUNTIME_DIR",
               "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME",
               "DBUS_SESSION_BUS_ADDRESS", "OPR_RIG_ID"]
TAG = "RIG_SYSTEMD_UNIT"


def fail(message, code=1):
    print(message, file=sys.stderr)
    sys.exit(code)


def home():
    return os.environ.get("HOME") or fail("systemctl (rig): no HOME")


def unit_dir():
    config = os.environ.get("XDG_CONFIG_HOME") or os.path.join(home(), ".config")
    return os.path.join(config, "systemd", "user")


def state_dir():
    path = os.environ.get("RIG_SYSTEMD_STATE")
    if not path:
        runtime = os.environ.get("XDG_RUNTIME_DIR") or fail(
            "Failed to connect to user scope bus via local transport: $XDG_RUNTIME_DIR not set")
        path = os.path.join(runtime, "rig-systemd")
    os.makedirs(path, mode=0o700, exist_ok=True)
    return path


def log_dir():
    path = os.environ.get("RIG_SYSTEMD_LOGS") or state_dir()
    os.makedirs(path, exist_ok=True)
    return path


def unit_name(name):
    return name if "." in name else name + ".service"


def unit_path(name):
    return os.path.join(unit_dir(), name)


def wants_link(name):
    return os.path.join(unit_dir(), "default.target.wants", name)


def specifiers(value, name):
    # The specifiers a user unit of Paperclip's kind uses; %% and $$ last.
    out, i = [], 0
    table = {"h": home(), "u": os.environ.get("USER", ""), "n": name,
             "t": os.environ.get("XDG_RUNTIME_DIR", ""), "%": "%"}
    while i < len(value):
        if value[i] == "%" and i + 1 < len(value) and value[i + 1] in table:
            out.append(table[value[i + 1]])
            i += 2
        else:
            out.append(value[i])
            i += 1
    return "".join(out).replace("$$", "$")


def parse_unit(name):
    """The unit file as {section: [(key, value)]}, or None when there is none."""
    path = unit_path(name)
    if not os.path.isfile(path):
        return None
    sections, current = {}, None
    with open(path, encoding="utf-8") as handle:
        for raw in handle:
            line = raw.strip()
            if not line or line[0] in "#;":
                continue
            if line.startswith("[") and line.endswith("]"):
                current = sections.setdefault(line[1:-1], [])
            elif current is not None and "=" in line:
                key, _, value = line.partition("=")
                current.append((key.strip(), value.strip()))
    return sections


def service_value(unit, key, default=None):
    values = [v for k, v in unit.get("Service", []) if k == key]
    return values[-1] if values else default


def seconds(value, default):
    if not value:
        return default
    value = value.strip()
    for suffix, factor in (("min", 60), ("ms", 0.001), ("s", 1), ("m", 60)):
        if value.endswith(suffix):
            try:
                return float(value[: -len(suffix)]) * factor
            except ValueError:
                return default
    try:
        return float(value)
    except ValueError:
        return default


# ------------------------------------------------------------------ state ----

def record_path(name):
    return os.path.join(state_dir(), name + ".json")


def load(name):
    try:
        with open(record_path(name), encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def save(name, record):
    tmp = record_path(name) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(record, handle)
    os.replace(tmp, record_path(name))


def lock():
    handle = open(os.path.join(state_dir(), "manager.lock"), "w")
    fcntl.flock(handle, fcntl.LOCK_EX)
    return handle


def proc_start(pid):
    """The process's start time in ticks, or None when it is gone or a zombie."""
    try:
        with open("/proc/%d/stat" % pid, encoding="utf-8") as handle:
            fields = handle.read().rsplit(")", 1)[1].split()
    except (OSError, IndexError):
        return None
    return None if fields[0] in ("Z", "X") else fields[19]


def alive(record):
    pid = record.get("pid") or 0
    return pid > 0 and proc_start(pid) == record.get("start")


def tagged(tag):
    """Every live process of this user that the unit started: the cgroup."""
    pids, needle = [], b"\0" + ("%s=%s" % (TAG, tag)).encode() + b"\0"
    uid, me = os.getuid(), (os.getpid(), os.getppid())
    for entry in os.listdir("/proc"):
        if not entry.isdigit() or int(entry) in me:
            continue
        try:
            if os.stat("/proc/" + entry).st_uid != uid:
                continue
            with open("/proc/%s/environ" % entry, "rb") as handle:
                if needle in b"\0" + handle.read() + b"\0" and proc_start(int(entry)):
                    pids.append(int(entry))
        except OSError:
            continue
    return pids


def unit_tag(name):
    return "%s/%s" % (os.environ.get("OPR_RIG_ID", "none"), name)


def active_state(name):
    record = load(name)
    if alive(record):
        return "active", "running"
    # Ended with no stop asked for (a stop clears the pid): systemd's failed.
    if record.get("pid") or record.get("result") not in (None, "success"):
        return "failed", "failed"
    return "inactive", "dead"


def file_state(name, unit):
    if unit is None:
        return ""
    if os.path.lexists(wants_link(name)):
        return "enabled"
    wanted = [v for k, v in unit.get("Install", []) if k in ("WantedBy", "RequiredBy")]
    return "disabled" if wanted else "static"


def properties(name):
    unit = parse_unit(name)
    record = load(name)
    active, sub = active_state(name)
    return {
        "LoadState": "loaded" if unit is not None else "not-found",
        "ActiveState": active,
        "SubState": sub,
        "UnitFileState": file_state(name, unit),
        "Result": "exit-code" if active == "failed" else record.get("result", "success"),
        "MainPID": str(record.get("pid", 0) if active == "active" else 0),
        "ExecMainStatus": str(record.get("status", 0)),
        "NRestarts": "0",
    }


# ---------------------------------------------------------------- actions ----

def start(name):
    unit = parse_unit(name)
    if unit is None:
        fail("Failed to start %s: Unit %s not found." % (name, name), 5)
    if active_state(name)[0] == "active":
        return
    exec_start = service_value(unit, "ExecStart")
    if not exec_start:
        fail("Failed to start %s: Unit %s has no ExecStart= setting." % (name, name), 1)
    argv = shlex.split(specifiers(exec_start.lstrip("-@:+!"), name))
    env = {key: os.environ[key] for key in MANAGER_ENV if key in os.environ}
    for _, value in [kv for kv in unit.get("Service", []) if kv[0] == "Environment"]:
        for assignment in shlex.split(specifiers(value, name)):
            key, sep, val = assignment.partition("=")
            if sep:
                env[key] = val
    env[TAG] = unit_tag(name)
    cwd = specifiers(service_value(unit, "WorkingDirectory", "~"), name)
    cwd = home() if cwd in ("~", "") else cwd
    logfile = open(os.path.join(log_dir(), name + ".log"), "ab")
    try:
        child = subprocess.Popen(argv, env=env, cwd=cwd, stdin=subprocess.DEVNULL,
                                 stdout=logfile, stderr=subprocess.STDOUT,
                                 start_new_session=True, close_fds=True)
    except OSError as error:
        save(name, {"pid": 0, "result": "exit-code", "status": 203})
        fail("Job for %s failed: %s" % (name, error.strerror), 1)
    finally:
        logfile.close()
    record = {"pid": child.pid, "start": proc_start(child.pid), "result": "success",
              "status": 0, "tag": unit_tag(name), "argv": argv}
    save(name, record)
    # A process that dies at once is a failed start, as systemd reports one.
    time.sleep(0.3)
    code = child.poll()
    if code is not None:
        record.update(pid=0, result="exit-code", status=code)
        save(name, record)
        fail("Job for %s failed because the control process exited with error code.\n"
             "See \"dev/rig logs units\" for details." % name, 1)


def stop(name):
    unit = parse_unit(name)
    record = load(name)
    tag = record.get("tag") or unit_tag(name)
    pids = tagged(tag)
    if not pids and not alive(record):
        if unit is None:
            fail("Failed to stop %s: Unit %s not loaded." % (name, name), 5)
        return  # inactive stays inactive, failed stays failed until reset-failed
    timeout = seconds(service_value(unit or {}, "TimeoutStopSec"), 90.0)
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and tagged(tag):
        time.sleep(0.2)
    for pid in tagged(tag):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    record.update(pid=0, result="success", status=0)
    save(name, record)


def enable(name, quiet):
    unit = parse_unit(name)
    if unit is None:
        fail("Failed to enable unit: Unit file %s does not exist." % name, 1)
    if file_state(name, unit) == "static":
        return
    link = wants_link(name)
    if not os.path.lexists(link):
        os.makedirs(os.path.dirname(link), exist_ok=True)
        os.symlink(unit_path(name), link)
        if not quiet:
            print("Created symlink '%s' → '%s'." % (link, unit_path(name)), file=sys.stderr)


def disable(name, quiet):
    link = wants_link(name)
    if os.path.lexists(link):
        os.unlink(link)
        if not quiet:
            print("Removed '%s'." % link, file=sys.stderr)


def known_units():
    try:
        return sorted(f for f in os.listdir(unit_dir())
                      if os.path.isfile(unit_path(f)) and "." in f)
    except OSError:
        return []


# ------------------------------------------------------------------- main ----

def main(argv):
    log = os.environ.get("RIG_STUB_LOG")
    if log:
        with open(log, "a", encoding="utf-8") as handle:
            handle.write("systemctl %s\n" % " ".join(argv))

    user, quiet, now, value_only, wanted, words = False, False, False, False, [], []
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--user":
            user = True
        elif arg in ("--quiet", "-q"):
            quiet = True
        elif arg == "--now":
            now = True
        elif arg == "--value":
            value_only = True
        elif arg.startswith("--property="):
            wanted += arg.split("=", 1)[1].split(",")
        elif arg in ("--property", "-p") and i + 1 < len(argv):
            i += 1
            wanted += argv[i].split(",")
        elif arg.startswith("-p") and len(arg) > 2:
            wanted += arg[2:].split(",")
        elif arg.startswith("-"):
            pass  # --no-pager, --no-block, --full, --plain, --no-legend, --all
        else:
            words.append(arg)
        i += 1

    if not user:
        fail("systemctl (rig): the rig has no system manager; only --user is modelled", 1)
    if not words:
        words = ["list-units"]
    verb, names = words[0], [unit_name(n) for n in words[1:]]

    if verb == "show-environment":
        for key in sorted(k for k in MANAGER_ENV if k in os.environ):
            print("%s=%s" % (key, os.environ[key]))
        return 0
    if verb in ("daemon-reload", "daemon-reexec"):
        return 0
    if verb == "show":
        if not names:
            print("Version=rig stand-in\nSystemState=running")
            return 0
        for n, name in enumerate(names):
            props = properties(name)
            keys = [k for k in wanted if k in props] if wanted else PROPERTIES
            if n:
                print()
            for key in keys:
                print(props[key] if value_only else "%s=%s" % (key, props[key]))
        return 0
    if verb in ("start", "stop", "restart", "try-restart", "reload-or-restart",
                "enable", "disable", "reset-failed") and not names and verb != "reset-failed":
        fail("Too few arguments.", 1)
    if verb in ("start", "stop", "restart", "try-restart", "reload-or-restart"):
        with lock():
            for name in names:
                if verb == "try-restart" and active_state(name)[0] != "active":
                    continue
                if verb != "start":
                    stop(name)
                if verb != "stop":
                    start(name)
        return 0
    if verb in ("enable", "disable"):
        with lock():
            for name in names:
                (enable if verb == "enable" else disable)(name, quiet)
                if now:
                    (start if verb == "enable" else stop)(name)
        return 0
    if verb == "reset-failed":
        with lock():
            for name in names or [f[:-5] for f in os.listdir(state_dir()) if f.endswith(".json")]:
                record = load(name)
                if record and active_state(name)[0] == "failed":
                    record.update(pid=0, result="success", status=0)
                    save(name, record)
        return 0
    if verb in ("is-active", "is-failed"):
        states = [active_state(name)[0] for name in names]
        if not quiet:
            print("\n".join(states))
        target = "active" if verb == "is-active" else "failed"
        return 0 if any(s == target for s in states) else (3 if verb == "is-active" else 1)
    if verb == "is-enabled":
        code = 1
        for name in names:
            unit = parse_unit(name)
            if unit is None:
                print("Failed to get unit file state for %s: No such file or directory" % name,
                      file=sys.stderr)
                continue
            state = file_state(name, unit)
            if not quiet:
                print(state)
            code = 0 if state in ("enabled", "static") else code
        return code
    if verb == "status":
        code = 0
        for name in names:
            props = properties(name)
            if props["LoadState"] == "not-found":
                print("Unit %s could not be found." % name, file=sys.stderr)
                code = max(code, 4)
                continue
            print("● %s (rig stand-in)\n     Loaded: %s (%s; %s)\n     Active: %s (%s)%s" % (
                name, props["LoadState"], unit_path(name), props["UnitFileState"],
                props["ActiveState"], props["SubState"],
                "\n   Main PID: %s" % props["MainPID"] if props["MainPID"] != "0" else ""))
            code = max(code, 0 if props["ActiveState"] == "active" else 3)
        return code
    if verb == "list-unit-files":
        for name in known_units():
            print("%s %s" % (name, file_state(name, parse_unit(name))))
        return 0
    if verb == "list-units":
        for name in known_units():
            props = properties(name)
            if props["ActiveState"] != "inactive":
                print("%s %s %s %s" % (name, props["LoadState"], props["ActiveState"], props["SubState"]))
        return 0
    fail("systemctl (rig): '%s' is not modelled by the rig's user manager" % verb, 1)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
