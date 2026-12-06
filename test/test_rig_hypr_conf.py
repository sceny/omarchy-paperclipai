#!/usr/bin/env python3
"""The rig's Hyprland config is Lua: Hyprland 0.57 reads a config given with -c
as Lua whatever its name, and a classic one fails to parse there."""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DISPLAY = ROOT / "dev" / "rig.d" / "display.sh"
LIB = ROOT / "dev" / "rig.d" / "lib.sh"

# Stands in for Hyprland's `hl` table and prints what the config asked for.
LUA_STUB = """
local seen = {}
hl = {
  monitor = function(t) seen.mode = t.mode end,
  config = function(t)
    seen.autoreload = t.misc.disable_autoreload
    seen.suppress = t.debug.suppress_errors
  end,
}
dofile(arg[1])
print(seen.mode, tostring(seen.autoreload), tostring(seen.suppress))
"""


def main():
    failures = 0

    def check(name, ok, detail=""):
        nonlocal failures
        print(("ok   " if ok else "FAIL ") + name + (f": {detail}" if detail and not ok else ""))
        failures += 0 if ok else 1

    check("the config path is a .lua file",
          re.search(r'RIG_HYPR_CONF="\$RIG_SESSION/hyprland\.lua"', LIB.read_text()) is not None)

    with tempfile.TemporaryDirectory() as tmp:
        conf = Path(tmp) / "hyprland.lua"
        done = subprocess.run(["bash", "-c", 'source "$1"; RIG_HYPR_CONF=$2; rig_write_hypr_conf', "t",
                               str(DISPLAY), str(conf)], capture_output=True, text=True, timeout=30)
        check("rig_write_hypr_conf writes the file", done.returncode == 0 and conf.is_file(), done.stderr)
        text = conf.read_text() if conf.is_file() else ""
        check("no classic category block", not re.search(r"(?m)^\s*\w+\s*\{\s*$", text), text)
        check("no classic monitor line", not re.search(r"(?m)^\s*monitor\s*=", text), text)

        lua = shutil.which("lua") or shutil.which("luajit")
        if lua:
            stub = Path(tmp) / "stub.lua"
            stub.write_text(LUA_STUB)
            done = subprocess.run([lua, str(stub), str(conf)], capture_output=True, text=True, timeout=30)
            check("the config runs as Lua and sets the output, autoreload and errors",
                  done.returncode == 0 and done.stdout.split() == ["1280x720@60", "true", "true"],
                  done.stdout + done.stderr)
        else:
            print("skip the config runs as Lua: no lua on PATH")

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
