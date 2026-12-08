#!/bin/bash
# Exercises dev/follow-develop against throwaway bare repos in a temp dir. No
# network, no real shell, no host plugins: every path is overridden.
set -uo pipefail
HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
SCRIPT=$HERE/../dev/follow-develop
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
export FOLLOW_PLUGINS_DIR=$T/plugins FOLLOW_STATE_DIR=$T/state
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

# Counting-review gate. The stub checker passes a commit listed in $REVIEWED
# against its base; it needs a token in the environment, as the real one does.
GATE=p.gate
G=$FOLLOW_PLUGINS_DIR/$GATE
export REVIEWED=$T/reviewed TOKEN=$T/token FOLLOW_TOKEN_FILE=$T/token
: >"$REVIEWED"; printf 't-token\n' >"$TOKEN"
cat >"$T/stub" <<'EOF'
#!/bin/bash
while (($#)); do
  case $1 in
    --commit) c=$2 ;;
    --base) b=$2 ;;
  esac
  shift
done
[[ -n ${GITHUB_TOKEN:-} ]] || exit 2
grep -qxF "$c $b" "$REVIEWED"
EOF
git init -q --bare -b main "$T/$GATE.git"
git clone -q "$T/$GATE.git" "$T/work/$GATE" 2>/dev/null
( cd "$T/work/$GATE" && git switch -q -c main && mkdir dev && cp "$T/stub" dev/counting-review-check \
  && chmod +x dev/counting-review-check && touch ok && git add ok dev && git commit -qm init \
  && git push -q origin main && git switch -q -c develop && git push -q origin develop )
git clone -q -b develop "$T/$GATE.git" "$G"
gate_run() { FOLLOW_PLUGINS=$GATE FOLLOW_COUNTING_REVIEW=$GATE run; }
approve() { printf '%s %s\n' "$(git -C "$T/work/$GATE" rev-parse "$1")" "$2" >>"$REVIEWED"; }

rm -f "$T/restarted"
before=$(git -C "$G" rev-parse HEAD)
push_change $GATE g1
gate_run
check "unreviewed commit is held: rc 0, HEAD unmoved, no restart" \
  '[[ $(cat $T/rc) == 0 && $(git -C $G rev-parse HEAD) == $before && ! -e $T/restarted ]] && grep -q "held: no counting review" $T/out'
approve develop develop
gate_run
check "reviewed commit merges and restarts once" '[[ $(git -C $G rev-parse HEAD) == $(git -C $T/$GATE.git rev-parse develop) && -e $T/restarted ]]'
rm -f "$T/restarted"

before=$(git -C "$G" rev-parse HEAD)
( cd "$T/work/$GATE" && git switch -q main && echo m >m && git add m && git commit -qm m1 && git push -q origin main \
  && git switch -q develop && git merge -q --no-ff -m "merge main" main && git push -q origin develop )
gate_run
check "develop-sync merge held until its main side is reviewed" '[[ $(git -C $G rev-parse HEAD) == $before ]] && grep -q held $T/out'
approve main main
gate_run
check "develop-sync merge passes through its reviewed main side" '[[ $(git -C $G rev-parse HEAD) == $(git -C $T/$GATE.git rev-parse develop) ]]'
rm -f "$T/restarted"

push_change $GATE g3
approve develop develop
before=$(git -C "$G" rev-parse HEAD)
rm -f "$TOKEN"
gate_run
check "no read token: held, nothing merged" '[[ $(git -C $G rev-parse HEAD) == $before ]] && grep -q "no GitHub read token" $T/out'
printf 't-token\n' >"$TOKEN"
gate_run
check "token back: the reviewed commit merges" '[[ $(git -C $G rev-parse HEAD) == $(git -C $T/$GATE.git rev-parse develop) ]]'
rm -f "$T/restarted"

before=$(git -C "$G" rev-parse HEAD)
( cd "$T/work/$GATE" && git switch -q develop && printf '#!/bin/bash\nexit 0\n' >dev/counting-review-check \
  && git add dev && git commit -qm "weaken the checker" && git push -q origin develop )
gate_run
check "a commit that weakens the checker is judged by the installed one: held" '[[ $(git -C $G rev-parse HEAD) == $before ]] && grep -q held $T/out'
approve develop develop
gate_run
check "once reviewed by that checker, it merges" '[[ $(git -C $G rev-parse HEAD) == $(git -C $T/$GATE.git rev-parse develop) ]]'

mkdir -p "$T/bin"; printf '#!/bin/bash\nexit 0\n' >"$T/bin/systemctl"; chmod +x "$T/bin/systemctl"
DROPIN=$T/units/sceny-plugins-follow-develop.service.d/counting-review-token.conf
PATH=$T/bin:$PATH FOLLOW_UNIT_DIR=$T/units FOLLOW_INSTALL_DIR=$T/inst FOLLOW_TOKEN_FILE=/srv/token bash "$SCRIPT" install >/dev/null 2>&1
check "install writes the drop-in that loads the owner's token" 'grep -qxF "[Service]" $DROPIN && grep -qxF "LoadCredential=github-read-token:/srv/token" $DROPIN'
PATH=$T/bin:$PATH FOLLOW_UNIT_DIR=$T/units FOLLOW_INSTALL_DIR=$T/inst bash "$SCRIPT" uninstall >/dev/null 2>&1
check "uninstall removes the drop-in and its folder" '[[ ! -e $T/units/sceny-plugins-follow-develop.service.d ]]'

echo "failures: $fails"
exit $((fails > 0))
