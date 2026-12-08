#!/bin/bash
# Exercises dev/follow-develop against throwaway bare repos in a temp dir. No
# network, no real shell, no host plugins: every path is overridden.
set -uo pipefail
HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
SCRIPT=$HERE/../dev/follow-develop
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
export FOLLOW_PLUGINS_DIR=$T/plugins FOLLOW_STATE_DIR=$T/state FOLLOW_TOKEN_FILE=$T/no-token
export FOLLOW_PLUGINS="p.one p.two p.three p.link p.plain p.four:master"
export FOLLOW_PING_CMD="true" FOLLOW_PING_RETRY_SEC=0
export FOLLOW_RESTART_CMD="$T/restart"
printf '#!/bin/bash\n[[ ! -e "%s/notready" ]] || { echo "Omarchy shell did not become ready after restart." >&2; exit 1; }\n[[ ! -e "%s/locked" ]] || { echo "Refusing to restart Omarchy shell while the session is locked." >&2; exit 1; }\n[[ ! -e /proc/self/fd/9 ]] || touch "%s/leaked"\ntouch "%s/restarted"\n' "$T" "$T" "$T" "$T" >"$T/restart"; chmod +x "$T/restart"
export FOLLOW_VALIDATE_CMD="$T/validate"
printf '#!/bin/bash\n[[ -f "$1/ok" ]]\n' >"$T/validate"; chmod +x "$T/validate"
export FOLLOW_REPORT_CMD=$T/report
cat >"$T/report" <<EOF
#!/bin/bash
printf '%s\n' "\$*" >>"$T/reports"
cat >>"$T/reports"; echo >>"$T/reports"
if [[ -e "$T/report-fail" ]]; then echo '{"ok":false}'; else echo '{"ok":true}'; fi
EOF
chmod +x "$T/report"
fails=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fails=$((fails+1)); fi; }
run() { bash "$SCRIPT" run >"$T/out" 2>&1; echo $? >"$T/rc"; }

mkdir -p "$FOLLOW_PLUGINS_DIR" "$T/work"
for p in p.one p.two p.three; do
  git init -q --bare -b main "$T/$p.git"
  git clone -q "$T/$p.git" "$T/work/$p" 2>/dev/null
  ( cd "$T/work/$p" && git switch -q -c main && touch ok && git add ok && git commit -qm init \
    && git push -q origin main && git switch -q -c develop && git push -q origin develop )
  git clone -q -b develop "$T/$p.git" "$FOLLOW_PLUGINS_DIR/$p"
done
# p.four has only a master branch and is named with its branch: id:branch.
git init -q --bare -b master "$T/p.four.git"
git clone -q "$T/p.four.git" "$T/work/p.four" 2>/dev/null
( cd "$T/work/p.four" && git switch -q -c master && touch ok && git add ok && git commit -qm init && git push -q origin master )
git clone -q -b master "$T/p.four.git" "$FOLLOW_PLUGINS_DIR/p.four"
mkdir "$T/target" "$FOLLOW_PLUGINS_DIR/p.plain"; ln -s "$T/target" "$FOLLOW_PLUGINS_DIR/p.link"

push_change() { ( cd "$T/work/$1" && git switch -q "${3:-develop}" && echo "$2" >f && git add f && git commit -qm "$2" && git push -q origin "${3:-develop}" ); }

run
check "up to date: rc 0, no restart" '[[ $(cat $T/rc) == 0 && ! -e $T/restarted ]]'
check "symlink and non-git copy are skipped" 'grep -q "symlink" $T/out && grep -q "not a git checkout" $T/out'

push_change p.one c1
push_change p.two c1
run
check "merge on develop reaches p.one" '[[ $(git -C $FOLLOW_PLUGINS_DIR/p.one rev-parse HEAD) == $(git -C $T/p.one.git rev-parse develop) ]]'
check "rc 0 and one restart, logged" '[[ $(cat $T/rc) == 0 && -e $T/restarted ]] && grep -q "\"result\":\"restarted\"" $T/out && [[ $(grep -c restarted $FOLLOW_STATE_DIR/follow-develop.jsonl) == 1 ]]'
check "marker is gone after the restart" '[[ ! -e $FOLLOW_STATE_DIR/restart-pending ]]'
check "log has an updated line with from/to" 'jq -e "select(.plugin==\"p.one\" and .result==\"updated\" and .from!=.to)" $FOLLOW_STATE_DIR/follow-develop.jsonl >/dev/null'
rm -f "$T/restarted"

# A locked session refuses the restart: keep the marker, restart on a later pass.
touch "$T/locked"
push_change p.one c-locked
run
check "locked session: restart deferred, rc 0, marker kept" '[[ $(cat $T/rc) == 0 && ! -e $T/restarted && -e $FOLLOW_STATE_DIR/restart-pending ]] && grep -q restart-deferred $T/out'
run
check "still locked, nothing changed: retried, still deferred" '[[ ! -e $T/restarted ]] && grep -q restart-deferred $T/out'
rm -f "$T/locked"
run
check "unlocked, nothing changed: the kept restart runs once" '[[ -e $T/restarted && ! -e $FOLLOW_STATE_DIR/restart-pending ]]'
rm -f "$T/restarted"
run
check "then nothing changed: no restart" '[[ ! -e $T/restarted ]]'

# A clean checkout ahead of its branch (an install of a branch under review) has
# nothing to take: no update, no restart marker, on this pass or the next (SCE-2983).
( cd "$FOLLOW_PLUGINS_DIR/p.one" && echo local >g && git add g && git commit -qm ahead )
ahead=$(git -C "$FOLLOW_PLUGINS_DIR/p.one" rev-parse HEAD)
run
check "ahead of its branch: logged ahead, rc 0, no marker, no restart" '[[ $(cat $T/rc) == 0 && ! -e $T/restarted && ! -e $FOLLOW_STATE_DIR/restart-pending ]] && jq -e "select(.plugin==\"p.one\" and .result==\"ahead\" and .from==\"$ahead\")" $T/out >/dev/null && ! grep -q "\"plugin\":\"p.one\",\"result\":\"updated\"" $T/out'
run
check "still ahead on the next pass: still no restart, HEAD unmoved" '[[ ! -e $T/restarted && ! -e $FOLLOW_STATE_DIR/restart-pending && $(git -C $FOLLOW_PLUGINS_DIR/p.one rev-parse HEAD) == $ahead ]] && grep -q "\"result\":\"ahead\"" $T/out'
git -C "$FOLLOW_PLUGINS_DIR/p.one" reset -q --hard HEAD~1

# id:branch follows that branch, not FOLLOW_BRANCH; a plain id still follows FOLLOW_BRANCH.
push_change p.four m1 master
run
check "id:branch follows its own branch (master), not develop" '[[ $(git -C $FOLLOW_PLUGINS_DIR/p.four rev-parse HEAD) == $(git -C $T/p.four.git rev-parse master) && $(cat $T/rc) == 0 ]] && jq -e "select(.plugin==\"p.four\" and .result==\"updated\")" $FOLLOW_STATE_DIR/follow-develop.jsonl >/dev/null'
check "the id:branch update restarts the shell once" '[[ -e $T/restarted && ! -e $FOLLOW_STATE_DIR/restart-pending ]]'
rm -f "$T/restarted"
git -C "$FOLLOW_PLUGINS_DIR/p.four" switch -q -c feature
push_change p.four m2 master
run
check "id:branch checkout on another branch is left alone, naming its branch" '[[ $(git -C $FOLLOW_PLUGINS_DIR/p.four symbolic-ref --short HEAD) == feature ]] && grep -q "not master" $T/out'
git -C "$FOLLOW_PLUGINS_DIR/p.four" switch -q master
run
check "back on master: it catches up" '[[ $(git -C $FOLLOW_PLUGINS_DIR/p.four rev-parse HEAD) == $(git -C $T/p.four.git rev-parse master) ]]'
rm -f "$T/restarted"

# The restart script gives up after 2 seconds; a shell that answers a little
# later was restarted. One that never answers is deferred, and the next pass
# tries again even though nothing answers a ping (the restart is its recovery).
touch "$T/notready"
push_change p.one c-slow
FOLLOW_READY_WAIT_SEC=2 run
check "slow shell that answers in time counts as restarted" '[[ ! -e $FOLLOW_STATE_DIR/restart-pending ]] && grep -q "ready after the restart script gave up" $T/out'
push_change p.one c-dead
printf '#!/bin/bash\n[[ ! -e "%s/pinged" ]] || exit 1\ntouch "%s/pinged"\n' "$T" "$T" >"$T/ping_once"; chmod +x "$T/ping_once"; rm -f "$T/pinged"
FOLLOW_READY_WAIT_SEC=1 FOLLOW_PING_CMD="$T/ping_once" run
check "restart gave up and shell is down: deferred" '[[ $(cat $FOLLOW_STATE_DIR/restart-pending) == deferred ]] && grep -q restart-deferred $T/out'
rm -f "$T/notready"
FOLLOW_PING_CMD=false run
check "shell still down, marker deferred: the restart is tried again and clears it" '[[ -e $T/restarted && ! -e $FOLLOW_STATE_DIR/restart-pending ]]'
rm -f "$T/restarted"

# No shell (logged out): no restart, the marker does not linger.
push_change p.one c-noshell
FOLLOW_PING_CMD=false run
check "no shell: restart skipped, marker cleared" '[[ ! -e $T/restarted && ! -e $FOLLOW_STATE_DIR/restart-pending ]] && grep -q restart-skipped $T/out'

git -C "$FOLLOW_PLUGINS_DIR/p.two" switch -q -c feature
push_change p.two c2
run
check "feature branch left alone" '[[ $(git -C $FOLLOW_PLUGINS_DIR/p.two symbolic-ref --short HEAD) == feature ]] && grep -q "not develop" $T/out'
git -C "$FOLLOW_PLUGINS_DIR/p.two" switch -q develop

echo dirty >>"$FOLLOW_PLUGINS_DIR/p.three/ok"
push_change p.three c1
run
check "dirty checkout left alone" 'grep -q "local changes" $T/out && [[ ! -e $FOLLOW_PLUGINS_DIR/p.three/f ]]'
git -C "$FOLLOW_PLUGINS_DIR/p.three" checkout -q -- ok

( cd "$T/work/p.three" && git rm -q ok && git commit -qm "break manifest" && git push -q origin develop )
before=$(git -C "$FOLLOW_PLUGINS_DIR/p.three" rev-parse HEAD)
run
check "failed validation rolls back and exits 1" '[[ $(git -C $FOLLOW_PLUGINS_DIR/p.three rev-parse HEAD) != $(git -C $T/p.three.git rev-parse develop) && $(cat $T/rc) == 1 ]] && grep -q rolled-back $T/out'
check "rollback target is the pre-pass commit" '[[ $(git -C $FOLLOW_PLUGINS_DIR/p.three rev-parse HEAD) == $before ]]'

run
check "second pass is idempotent (same result, still rolled back)" '[[ $(cat $T/rc) == 1 ]]'

check "the restart does not inherit the pass's lock" '[[ ! -e $T/leaked ]]'

# A skip spell is reported once, after 24 hours. FOLLOW_NOW sets the clock in
# hours from B; p.spell is a clean-or-dirty checkout toggled by the timeline.
B=1000000000
P=$FOLLOW_PLUGINS_DIR/p.spell
git clone -q -b develop "$T/p.two.git" "$P"
STATE=$T/state-spell
at() { FOLLOW_NOW=$((B + $1 * 3600)) FOLLOW_PLUGINS=p.spell FOLLOW_STATE_DIR=$STATE run; }
reports_of() { grep -c -- "--plugin p.spell" "$T/reports"; }
spell_since() { cut -d' ' -f2 "$STATE/skip-spells/p.spell"; }

: >"$T/reports"
echo dirty >>"$P/f"
at 0
check "first skip starts a spell, filed nothing yet" '[[ $(reports_of) == 0 && $(spell_since) == 0 ]] && grep -q "local changes" $T/out'
at 23
check "23 hours skipped: nothing is filed" '[[ $(reports_of) == 0 && $(spell_since) == 0 ]]'
at 25
check "25 hours skipped: filed once, with the plugin, the start and the reason" \
  '[[ $(reports_of) == 1 && $(spell_since) == 1 ]] && grep -q -- "--since $(date -u -d "@$B" +%FT%TZ)" $T/reports && grep -q "local changes in the checkout" $T/reports && jq -e "select(.plugin==\"p.spell\" and .result==\"reported\")" $STATE/follow-develop.jsonl >/dev/null'
at 26
check "still the same spell an hour later: not filed again" '[[ $(reports_of) == 1 ]]'
git -C "$P" checkout -q -- f
at 27
check "a clean pass ends the spell and drops its record" '[[ ! -e $STATE/skip-spells/p.spell ]] && grep -q "\"result\":\"up-to-date\"" $T/out'
echo dirty >>"$P/f"
at 28
at 40
check "a second spell counts from its own start: 12 hours in, nothing filed" '[[ $(reports_of) == 1 && $(spell_since) == 0 ]]'
at 53
check "second spell at 25 hours: filed again, once" '[[ $(reports_of) == 2 && $(spell_since) == 1 ]]'
git -C "$P" checkout -q -- f
at 54
echo dirty >>"$P/f"
at 55
touch "$T/report-fail"
at 81
check "a failed report is logged and kept unreported" '[[ $(reports_of) == 3 && $(spell_since) == 0 ]] && grep -q report-failed $STATE/follow-develop.jsonl'
rm -f "$T/report-fail"
at 82
check "the next pass files the kept report" '[[ $(reports_of) == 4 && $(spell_since) == 1 ]] && [[ $(jq -s "[.[] | select(.plugin==\"p.spell\" and .result==\"reported\")] | length" $STATE/follow-develop.jsonl) == 3 ]]'
git -C "$P" checkout -q -- f

: >"$T/reports"
STATE=$T/state-short
echo dirty >>"$P/f"
at 0
at 23
check "a 23 hour spell files nothing" '[[ $(reports_of) == 0 && $(spell_since) == 0 ]]'
git -C "$P" checkout -q -- f
at 24
check "a 23 hour spell ends clean without a report" '[[ $(reports_of) == 0 && ! -e $STATE/skip-spells/p.spell ]]'

# The gate: a gated plugin with a read token judges each new develop commit with
# the checkout's checker; the token reaches it by environment only.
git init -q --bare -b main "$T/p.gate.git"
git clone -q "$T/p.gate.git" "$T/work/p.gate" 2>/dev/null
( cd "$T/work/p.gate" && git switch -q -c main && touch ok && git add ok && git commit -qm init \
  && git push -q origin main && git switch -q -c develop && git push -q origin develop )
git clone -q -b develop "$T/p.gate.git" "$FOLLOW_PLUGINS_DIR/p.gate"
G=$FOLLOW_PLUGINS_DIR/p.gate
cat >"$T/check" <<EOF
#!/bin/bash
printf '%s\n' "\$*" >>"$T/checked"
[[ -z "\${GITHUB_TOKEN:-}" ]] || echo token-seen >>"$T/checked"
[[ ! -e "$T/check-fail" ]] || { echo "no counting review" >&2; exit 1; }
EOF
chmod +x "$T/check"
gate() { FOLLOW_PLUGINS=p.gate FOLLOW_GATED=p.gate FOLLOW_CHECK_CMD="$T/check" FOLLOW_TOKEN_FILE="$T/token" run; }
: >"$T/checked"; touch "$T/check-fail"
push_change p.gate g1
before=$(git -C $G rev-parse HEAD)
FOLLOW_PLUGINS=p.gate FOLLOW_GATED=p.gate FOLLOW_CHECK_CMD="$T/check" FOLLOW_TOKEN_FILE="$T/no-token" run
check "no token file: skipped and logged, checkout unchanged" \
  '[[ ! -s $T/checked && $(git -C $G rev-parse HEAD) == $before && $(cat $T/rc) == 0 ]] && jq -e "select(.plugin==\"p.gate\" and .result==\"skipped\" and (.detail|test(\"no read token\")))" $FOLLOW_STATE_DIR/follow-develop.jsonl >/dev/null'

printf 'tok-secret\n' >"$T/token"
push_change p.gate g2
before=$(git -C $G rev-parse HEAD)
gate
check "a commit with no counting review is not taken and is skipped with the reason" \
  '[[ $(git -C $G rev-parse HEAD) == $before && $(cat $T/rc) == 0 ]] && jq -e "select(.plugin==\"p.gate\" and .result==\"skipped\" and (.detail|test(\"no counting review\")))" $FOLLOW_STATE_DIR/follow-develop.jsonl >/dev/null'
check "the token reaches the checker by environment only" \
  'grep -q token-seen $T/checked && ! grep -q tok-secret $T/checked $T/out $FOLLOW_STATE_DIR/follow-develop.jsonl'

rm -f "$T/check-fail"; : >"$T/checked"
gate
check "every new commit judged against develop, then taken" \
  'grep -q -- "--commit $(git -C $T/p.gate.git rev-parse develop) --base develop" $T/checked && [[ $(git -C $G rev-parse HEAD) == $(git -C $T/p.gate.git rev-parse develop) ]]'

( cd "$T/work/p.gate" && git switch -q main && echo m >m && git add m && git commit -qm "on main" && git push -q origin main \
  && git switch -q develop && git merge -q --no-edit main && git push -q origin develop )
on_main=$(git -C "$T/p.gate.git" rev-parse main); merged=$(git -C "$T/p.gate.git" rev-parse develop)
: >"$T/checked"
gate
check "a commit already on main is not judged; a merge of main that adds nothing is not either" \
  '! grep -q "$on_main" $T/checked && ! grep -q "$merged" $T/checked && [[ $(git -C $G rev-parse HEAD) == $merged ]]'

# A release: dev/develop-sync's commit brings develop level with main. It is taken
# without a check of its own; a merge whose tree differs from its parents' merge
# is judged, and a failed judgement keeps it out.
W=$T/work/p.gate
( cd "$W" && git switch -q main && echo r >r && git add r && git commit -qm "release" && git push -q origin main \
  && git switch -q develop && echo d >d && git add d && git commit -qm "develop only" && git push -q origin develop )
dev_only=$(git -C "$W" rev-parse develop)
release=$(git -C "$W" commit-tree "$(git -C "$W" merge-tree --write-tree develop origin/main | head -1)" \
  -p develop -p origin/main -m "Release: develop brought level with main")
git -C "$W" push -q origin "$release:refs/heads/develop"
: >"$T/checked"
gate
check "a release merge is taken unjudged; the develop commit before it is judged" \
  '[[ $(git -C $G rev-parse HEAD) == $release ]] && grep -q "$dev_only" $T/checked && ! grep -q "$release" $T/checked'

bad=$(git -C "$W" commit-tree "$(git -C "$W" rev-parse "$dev_only^{tree}")" -p "$release" -p origin/main -m "Release: with a change")
git -C "$W" push -q origin "$bad:refs/heads/develop"
touch "$T/check-fail"; : >"$T/checked"
gate
check "a merge that changes its parents' tree is judged, and not taken" \
  '[[ $(git -C $G rev-parse HEAD) == $release && $(cat $T/rc) == 0 ]] && grep -q "$bad" $T/checked && jq -e "select(.plugin==\"p.gate\" and .result==\"skipped\" and (.detail|test(\"no counting review\")))" $FOLLOW_STATE_DIR/follow-develop.jsonl >/dev/null'
rm -f "$T/check-fail"

echo "failures: $fails"
exit $((fails > 0))
