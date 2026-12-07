#!/bin/bash
# Every check that needs no desktop. This is the build: the command exits
# non-zero if any of them does.
set -u
cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1

failed=0
run() {
  printf '== %s\n' "$*"
  "$@" || { printf '!! FAILED: %s\n' "$*" >&2; failed=1; }
}

run node test/test_model.mjs
run node test/test_inbox.mjs
run node test/test_open.mjs
run node test/test_transport.mjs
run node test/test_doctor_session.mjs
# Run by path, not as test.<name>: the standard library ships its own "test"
# package that wins over this directory on some systems.
run python3 test/test_transport.py
run python3 test/test_security_rules.py
run python3 test/test_private_text.py
run python3 test/test_tree_data.py
run python3 test/test_shell_argv.py
run python3 test/test_process_lists.py
run python3 test/test_pipefail_grep.py
run python3 test/test_state.py
run python3 test/test_notify.py
run python3 test/test_vendored_renderer.py
run python3 test/test_service.py
run python3 test/test_rig_hypr_conf.py
run python3 test/test_rig_systemctl.py
run bash test/test_follow_develop.sh
run python3 test/test_loaded_code.py
run python3 test/test_release_prepare.py
run python3 test/test_release_head.py
run python3 test/test_develop_sync.py
run python3 test/test_public_text.py
run python3 test/test_counting_review.py
run python3 test/test_release_hold.py
run python3 test/test_workflows.py
run python3 test/test_regression_recipe.py
run bash dev/regression.sh --self-check
# The mark under plain Qt, offscreen: its geometry, and that its motion stops.
# The test workflow sets SMOKE_MARK=required, so a runner without qml6 fails
# the build there instead of skipping the check.
if command -v qml6 >/dev/null 2>&1; then
  run env QT_QPA_PLATFORM=offscreen timeout 30 qml6 test/smoke_mark.qml
elif [ "${SMOKE_MARK:-}" = required ]; then
  printf '!! FAILED: test/smoke_mark.qml: no qml6\n' >&2
  failed=1
else
  printf '== skipped test/smoke_mark.qml: no qml6\n'
fi

exit "$failed"
