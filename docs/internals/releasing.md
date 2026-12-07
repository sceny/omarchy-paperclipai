# Pull requests and releases

`develop` is where work lands; `main` is what users get. Every change is a
short-lived branch from `develop` and a pull request into it. The steps for a
release are in [AGENTS.md](../../AGENTS.md), *Releasing*. This page holds the
chain every release follows, the checks that close one, and their templates.
Releasing a version to Omarchy is always the owner's call: releases and `main`
are the plugin manager's to run, never the author's.

Nothing private goes in a commit, an issue or a pull request: no tokens,
instance ids, host names, owner data, and no description of an unfixed
vulnerability.

| Check | Who | When |
|---|---|---|
| Review with a security check | Panel QA | every pull request |
| Regression in the rig | Panel QA | before every release |
| Cold install and upgrade | Plugin DevOps runs, Panel QA passes | before every release |
| Security review | the Plugin Security Reviewer | every release, patch included, opened with the regression |
| Go | the owner | before anything touches `main` |

## The release template

Every release is the same chain of tasks, created together when the release is
started. Nothing is added by hand later: a task found missing is a change to
this template. `X.Y.Z` is the version.

| Kind | When | Branch | Pull request into |
|---|---|---|---|
| **minor** | a new feature on `develop` | `release-X.Y.Z` from `develop` | the release head (below) into `main` |
| **patch** | fixes only on `develop` | the same as minor | the same as minor |
| **urgent** | a fix users need now, or a finding from outside; only after the owner's go for it | `fix-X.Y.Z` from `main` | `main`, then `main` into `develop` |

| # | Task | Role | After | Done when |
|---|---|---|---|---|
| R0 | the release (holds the status page) | the plugin manager | R1 to R8 | the release is published |
| R1 | prepare: `dev/release-prepare X.Y.Z` (version, CHANGELOG section, branch); for urgent, the fix itself is on this pull request, and the same change on a pull request into `develop` (*The release head*) | Panel Engineer | | the head has the version and its CHANGELOG section (`dev/release-notes` prints it); `test` is green on the first push |
| R2 | review with security check (the regular pull-request review) | Panel QA | R1 | PASS on the candidate SHA; for minor and patch, merged into `develop` |
| R3 | regression in the rig, cold install, upgrade from the live tag | Plugin DevOps runs, Panel QA gives the verdict | R2 | the regression record is PASS on the candidate SHA, with the *needs the owner's setup* list, which holds every open `needs-owner-setup` issue |
| R4 | release security review: the whole plugin, plus `last-tag..candidate` | the Plugin Security Reviewer | R2 | PASS on the candidate SHA; a FAIL rejects the candidate |
| R5 | the owner's machine on the candidate | Plugin DevOps | R3, R4 | the owner's folder is at the SHA and the shell is restarted after (*The owner's request*); the back date is on R0's status page |
| R6 | the owner's go: the status page and nothing else | the chief of staff carries it to the owner | R5 | the owner said go or no for that SHA |
| R7 | merge, tag, publish, back to `develop` (*Releasing* steps 2 and 3); for urgent, after the `merge-tree` gate (*The release head*) | Plugin DevOps | R6 | tag `vX.Y.Z` on a merge commit, never a squash; the release is published; `develop` is level with `main`, or the squashed fallback is recorded on R0 (*The release head*) |
| R8 | the owner's machine back on `develop` (*The owner's request*) | Plugin DevOps | R5 | the folder is on `develop`, `follow-develop`'s next line for it reads `updated` or `up-to-date`, and `dev/loaded-code` exits 0, by the back date at the latest |

- **The candidate is the head of R1's pull request when R2 passes.** R3 and R4
  start only then. A new commit on it voids R2 to R6: each runs again on the
  new head, and no task is created.
- **R8 runs on the first of four events:** the owner's go, the owner's no,
  the back date, or the owner asking for `develop`'s changes. Plugin DevOps
  keeps it `in_progress` from R5's close with an issue monitor on the back
  date, so the date wakes it with nobody watching. When R8 runs before the
  go, the open request is void: a new go request waits for R5 again.
- **R4 is always the full review.** Its kind is never decided per release.
- **R6 is asked only when the status page reads PASS for R2, R3, R4 and R5, all
  on one SHA.**
- **A finding from outside** starts an urgent chain for the next Z. Its R1
  fixes the class (*Every pull request*), not only the case.
- **The `release` workflow runs on a pull request into `main`.** For minor and
  patch that pull request opens at *Releasing* step 2, after the go, so the
  status page cannot hold its result: `dev/release-notes` in R1 shows the
  CHANGELOG section the `release` workflow will read. The workflow must then be
  green on the pull request before it is merged. An urgent chain's R1 is a pull
  request into `main`, so it runs on its first push.

## The release status page

One page holds the state of a release and is kept current on R0: the owner
and the team read it, and the go request is this page and a link to it. It
changes when a check's verdict or the candidate changes, never because time
passed. It holds nothing private beyond what the tasks already hold.

```markdown
# Paperclip X.Y.Z: <minor | patch | urgent>

**Candidate:** `<full SHA>` (head of <pull request link>)
**Why this release:** <one line; for urgent, the finding, linked>

## Pre-go checks (all PASS on the candidate SHA before the go request)

| Check | Task | Verdict | On SHA |
|---|---|---|---|
| CI (`test`) | <pull request checks link> | green / red | `<sha>` |
| Release notes (`dev/release-notes`) | R1 | section found / missing | `<sha>` |
| Review with security check | R2 | PASS / FAIL / not yet | `<sha>` |
| Regression in the rig | R3 | PASS / FAIL / not yet | `<sha>` |
| Cold install, upgrade from vLAST | R3 | PASS / FAIL / not yet | `<sha>` |
| Release security review | R4 | PASS / FAIL / not yet | `<sha>` |
| Owner's machine on the candidate, until `<back date>` | R5 | done / not yet | `<sha>` |

## Needs the owner's setup (for the owner)
- <item>, or *none*
- <every open issue labelled `needs-owner-setup`: one line with its link>, or *none*

## Outside findings this release answers
- <finding, link>, then <fix pull request>, then <its class test or lint>

## Next
- **<step>**, <role>, <after which task>
```

A row on another SHA than the candidate counts as not done. Nothing in the
table is removed or shortened for any kind.

## Preparing the branch: `dev/release-prepare`

A release pull request has its version and CHANGELOG section from the first
push. The `release` check on a pull request into `main` needs them: the version
in `manifest.json` has a `## X.Y.Z — YYYY-MM-DD` section in `CHANGELOG.md` with
entries and no tag yet. The script makes a branch that passes it before
anything is pushed.

```bash
dev/release-prepare 0.3.0                                         # release-0.3.0 from origin/develop
dev/release-prepare 0.2.1 --from main --note "What the fix does"  # fix-0.2.1 from origin/main
```

- From `develop`, `## Unreleased` becomes the version's section (it must have
  entries). From `main` there is no Unreleased section: the section is added
  above the newest version with each `--note` under *Fixes* (at least one).
- It sets `"version"`, commits both files (`--no-commit` leaves them staged, uncommitted)
  and prints the next step. Write the section's remaining groups after it.
- It refuses a version already tagged (here or on origin), one not above the
  base's version, one the base's CHANGELOG already has, an empty Unreleased
  section, an existing branch and a tree with tracked changes.
- Tested in `test/test_release_prepare.py`, which runs `dev/release-notes`,
  the `release` workflow's own extraction, on what the script wrote.

The release pull request into `main` is merged with a merge commit. The ruleset
on `main` allows that method only, so GitHub refuses a squash or a rebase before
the merge. The `release` run on `main` checks it again after tagging, as a
second check: a single-parent commit fails there.

## The release head: `dev/release-head`

A pull request into `main` reads every commit it brings. From `develop`, that is
every commit `develop` has and `main` does not, so a commit already public on
`develop` is read again on each release, and one whose text a later check
rejects blocks the release. The release head avoids that: one commit on `main`
whose tree is the candidate's, and whose message is written for it.

```bash
dev/release-head 0.3.0    # release-head-0.3.0: parent origin/main, tree of origin/develop
git push -u origin release-head-0.3.0
gh pr create --base main --head release-head-0.3.0 --title "Release 0.3.0"
git rev-parse release-head-0.3.0^{tree}    # must equal the next line
git rev-parse origin/develop^{tree}
```

- It refuses a `manifest.json` on `origin/develop` whose version is not `X.Y.Z`,
  a `CHANGELOG.md` there with no section for it, a version already tagged here
  or on origin, and a branch that exists. It does not touch the working tree.
- The tree equality is checked before the merge. A different tree means
  `develop` moved after the script ran: run `dev/release-head` again, on the new
  head, and the checks of the candidate run on the new SHA.
- The merge is the one into `main` in *Releasing* step 2. The `release` run then
  merges `main` into `develop` with a merge commit, because a release head leaves
  `develop` with commits `main` does not have (`dev/develop-sync` makes that
  commit; a conflict fails the run, it never only warns). Once the run is done,
  `git merge-base --is-ancestor origin/main origin/develop` exits 0.
  `develop` takes only a commit with a `public-text` status, and GitHub takes a
  status only on a commit it has, so the run pushes that merge to a
  `develop-sync-X.Y.Z` branch, sets the status, pushes it to `develop` and
  deletes the branch. Tested in `test/test_develop_sync.py`.
- The run uses the `release.yml` of the commit pushed to `main`, not
  `develop`'s: a fix to the release run works from the release that carries it.
  0.3.0 was cut before the merge above existed, so its run only warned and
  `develop` was brought level by hand.
- **The back-merge is clean by design.** The run pushes it with the deploy key,
  outside the queue, so `main` stays a parent of `develop` whenever
  `dev/develop-sync` merges cleanly. Each kind makes sure it does:
  - **A minor or patch release cannot conflict.** The release head's tree is
    `develop`'s, and the hold keeps `develop` still until step 3 is done, so
    the merge of `main` into `develop` takes `develop`'s tree as it is.
  - **An urgent `fix-X.Y.Z` lands the same change on `develop` first.** Before
    its pull request into `main` merges, the same hunks (the version and the
    CHANGELOG section included) land on `develop` through a normal pull
    request; the queue squashes it, and that is fine. The gate before the merge
    into `main`: `git merge-tree --write-tree origin/develop <fix head>` exits
    0. Then the run's merge is clean too. When it does not, the conflicting
    hunks are brought to match on `develop` and the gate runs again; the
    fallback below is for what no change on `develop` can settle. The same hunks alone do not always
    pass it: a change on `develop` next to a fixed line still conflicts, so the
    gate is the command, not the diff.
  - **The fallback, when it still conflicts:** the run fails, and the back-merge
    is made by hand on a branch named `merge-main-X.Y.Z-into-develop`, never a
    task's branch (GitHub's merge message names the head branch, and
    `develop`'s `public-text` check reads that message). It goes through the
    queue, which squashes it, so `main` is not an ancestor of `develop` until
    the next release. Record that on the release status page and on the release
    task, not in the release notes. The next release head heals it: its tree is
    `develop`'s, so its sync is clean and `main` is an ancestor again.
  - **Rejected:** pushing a merge commit past the queue or the lock by hand. It
    would need the owner's go, for a property the next release restores by
    itself.

  Tested in `test/test_develop_sync.py`: an urgent fix landed on `develop`
  first, and a release head after a squashed back-merge.
- Tested in `test/test_release_head.py`, which builds the case in a throwaway
  repository: the commit that fails on `develop` passes on the release head.

## The release hold: `dev/release-hold`

The hold is the repository ruleset `release hold lock: develop`. Enforced, it
refuses every update to `develop`: the merge queue cannot merge a pull request,
and no push lands. Its only bypass is the release workflow's deploy key, so the
sync of `develop` to `main` still lands while held.

```bash
dev/release-hold install     # once per repository: the lock, disabled
dev/release-hold set         # hold: the lock is enforced
dev/release-hold fix 123 <sha> [--merge]   # let pull request 123 through while held, at its reviewed head
dev/release-hold lift        # release: the lock is disabled
dev/release-hold status      # the lock's enforcement and the merge queue
```

- The release manager runs `set` once the release-prepare pull request is
  approved and green, then lands that pull request with `fix <pr> <sha>`, `<sha>`
  the full head the review read. The candidate is the head of `develop` after that
  merge, so no change can reach `develop` between the candidate and the checks of
  *Releasing* steps 1a to 1c.
- Every fix to the candidate during steps 1a to 1c lands with `fix <pr> <sha>`.
  Nothing else merges into `develop` until the hold is lifted.
- The release manager runs `lift` after step 3 (the release has landed and
  `develop` is level with `main`), or when the release is called off: the owner
  says no, or the candidate is dropped.
- An urgent `fix-X.Y.Z` release does not touch the hold: its candidate is on
  `main`. Its pull request into `develop` (the same change first, *The release
  head*) goes through the queue like any other; while another release holds
  `develop`, it lands with `fix <pr> <sha>`.
- The hold never carries a back-merge as a merge commit: the queue squashes it,
  and `fix --merge` is refused with a merge queue. A conflicting back-merge
  takes the fallback in *The release head*, never a push past the lock.
- `fix <pr> <sha>` refuses any head but `<sha>` before it lifts the lock, then
  lifts the lock and merges the pull request at `<sha>`, and enforces the lock
  again, even when the merge fails. With the merge queue it adds the pull request
  with `expectedHeadOid` set to `<sha>` and waits for it to merge. It refuses
  while another pull request is queued. If another enters the queue during the
  window, the script enforces the lock again, removes that entry and `<pr>` from
  the queue, and stops; run `fix <pr> <sha>` again. Without a merge queue it
  squash-merges with `--match-head-commit <sha>`; `--merge` makes a merge commit
  instead, and with a merge queue it is refused, since the queue sets the method.
  The lock is down for that window only: a push to `develop` in that window lands.
  The fix is for the release manager to run, not for a pull request's author.
- `set`, `lift` and `fix` act on the lock at once. There is no status to post and
  no workflow to dispatch, so the hold works on a repository whose `main` has
  none of these scripts.
- `dev/release-hold` reads the base from `RELEASE_HOLD_BASE` (default `develop`)
  and the repository from `GITHUB_REPOSITORY`. Its tests are in
  `test/test_release_hold.py`.

## Every pull request

Run the checks with `test/run_all.sh`. A pull request that breaks one is not
merged. The reviewer (Panel QA) reads this list against the diff, and the author
never certifies their own change. The promises behind the list are in
[`docs/security.md`](../security.md).

A class is named by its mechanism before the fix: the fix starts with the
platform call that does the harm and the test that bans that call, checked
against the source of the Qt, Quickshell and Paperclip versions users run now.
A class drawn from the last finding's words catches only that case; one drawn
at the call catches the next variant.

1. **Values from outside never reach a command as an option or a page as markup.**
   Every value from the API or from agents (titles, details, names, `whyNow`)
   passed to a CLI is neutralised against option parsing (no leading `-`), and
   is escaped wherever it is rendered as markup. Text from the instance that
   reaches a notification body is checked against the daemon's own renderer,
   not against our escape (the vendored `Markup.render` in
   `test/vendor/omarchy-notifications/`). A url from the API opens only
   on the API's own origin (scheme, host and port), and never with a control
   character in it. A notification's words go
   to the daemon over D-Bus from stdin, not on a command line.
   Check: [`test/test_model.mjs`](../../test/test_model.mjs) (notification text),
   [`test/test_notify.py`](../../test/test_notify.py) (notification over D-Bus),
   [`test/test_open.mjs`](../../test/test_open.mjs) (window match, own origin),
   [`test/test_security_rules.py`](../../test/test_security_rules.py) (plain QML text).
2. **Nothing a person or an agent wrote reaches an AI session.**
   Nothing a person or an agent wrote goes into the doctor bundle, `AGENTS.md`,
   `prompt.txt` or any other AI-session input. The session is told that its
   files are untrusted data.
   Check: [`test/test_doctor_session.mjs`](../../test/test_doctor_session.mjs).
3. **HTTP clients are boxed in.**
   They follow no redirects, cap response size, and send nothing, token or not,
   except to an own-uid loopback listener or over https. An id goes into a
   request path only in the server's id shape (letters, digits, `-`, `_`); any
   other text in a path is quoted.
   Check: [`test/test_transport.py`](../../test/test_transport.py),
   [`test/test_transport.mjs`](../../test/test_transport.mjs),
   [`test/test_inbox.mjs`](../../test/test_inbox.mjs).
4. **State is private and does not pile up.**
   Files under the state directory are created with umask 077. Private text has
   a retention limit; a token file others can read is not used.
   Check: [`test/test_state.py`](../../test/test_state.py).
5. **Diffs stay reviewable.**
   No tracked text file contains a NUL byte.
   Check: [`test/test_security_rules.py`](../../test/test_security_rules.py).
6. **QML text is plain unless the plugin wrote it.**
   A new `Text`/`Label` in QML uses `textFormat: Text.PlainText` unless it
   renders only plugin-owned strings. The check is strict: it takes every
   `Text` and `Label` in `*.qml`, so a plugin-owned string gets the line too.
   Check: [`test/test_security_rules.py`](../../test/test_security_rules.py).
7. **Private text never reaches a command line.**
   `/proc/<pid>/cmdline` is readable by every local user. No title, reason,
   name or other text from the instance or an agent is an element of an argv
   the QML starts (`Util.execArgv`, `command:`, `.command =`). Every argv element
   that is not a string literal is on a reviewed allowlist in the test, with the
   reason it is not private text; a new one fails until a reviewer adds it. The
   notification text goes to `bin/omarchy-paperclip-notify` on stdin. A function
   whose parameter is an allowed bare name has every call of it read the same way.
   A value given by a compound assignment (`argv += x`, `id ||= x`) is read like one given by `=`.
   No script in `bin/`, `lib/` or `dev/` builds a shell string (`shell=True`,
   `os.system`, `bash -c`, `sh -c`) unless the line is on the allowlist with a reason.
   Check: [`test/test_private_text.py`](../../test/test_private_text.py),
   [`test/test_shell_argv.py`](../../test/test_shell_argv.py).
8. **Nothing reads the clipboard without a paste by the user.**
   No `*.qml` uses `TextInput`, `TextField`, `TextArea`, or an Omarchy `qs.Ui`
   component built on one (`NumberField`, `MultiSelect`, `SearchableDropdown`):
   Qt reads the clipboard in them by itself. No `clipboardText`, `wl-paste` or
   `cliphist` anywhere. A future text field is a plain-text `TextEdit`, never
   toggled read-only, as the Devices plugin's `PanelField`.
   Check: [`test/test_private_text.py`](../../test/test_private_text.py).
9. **Nothing private is in the tree.**
   No tracked text file holds a token (a JWT, a `Bearer` literal, a prefixed
   key, a private key block), a UUID that is not made up, a tailnet or LAN host
   name, a home path other than a placeholder, or an email address outside the
   allowlist. A made-up value passes; a new fixture goes on the lint's allowlist.
   Check: [`test/test_tree_data.py`](../../test/test_tree_data.py).
10. **No list of processes reaches an AI session.**
   Every agent the instance starts, and every command an agent runs, is a
   process of its service, and its command line carries the agent's key and the
   text it is sending. Nothing in `bin/`, `lib/` or `skills/` runs a tool that
   prints processes or their command lines (`systemctl status`, `systemd-cgls`,
   `loginctl user-status` or `session-status`, `ps`, `pgrep -a`, `top`,
   `/proc/<pid>/cmdline` or `environ`, `ss -p`, `netstat -p`, with `-p` in any
   flag), in a shell line, by its path (`/usr/bin/ps`), after a prefix (`sudo`,
   `timeout 5`) or as an argv list (`subprocess.run(["ps", "aux"])`), unless the line is on the allowlist with
   a reason. The doctor reads the
   service through `systemctl show` and a fixed list of properties, never
   `ExecStart` or `Environment`. A crash of the redacted probe names only the
   exception's type, and a number from the server is read as a number or as 0.
   Check: [`test/test_process_lists.py`](../../test/test_process_lists.py),
   [`test/test_doctor_session.mjs`](../../test/test_doctor_session.mjs),
   [`test/test_transport.py`](../../test/test_transport.py).
11. **Workflows hold no more access than they need, and no event text reaches a script.**
   No workflow runs on `pull_request_target` or `workflow_run`. The top-level
   `permissions` are read-only, and a job's write scope is on the reviewed list in
   the test with its reason. A `${{ github.event.* }}`, `github.head_ref` or
   `inputs.*` value is read through `env:`, never inside a `run:` line. Each
   `uses:` is pinned to a commit or a tag.
   Check: [`test/test_workflows.py`](../../test/test_workflows.py).
12. **What the shell keeps across polls has a bound.**
   Any map or list the shell keeps from one poll to the next, keyed by data
   from the instance (row keys, run ids), has a size bound that does not depend
   on how long the shell runs or how many ids the instance makes up, and a test
   that drives it past the bound. A cut list cannot say a row is gone, so it is
   no bound.
   Check: [`test/test_model.mjs`](../../test/test_model.mjs).
13. **A pull request cannot weaken its own counting check.**
   The counting check runs the checker from the base, but
   `.github/workflows/counting-review.yml` still runs from the pull request's own
   tree, so a pull request that edits that file can pass its own required check.
   Until the fix in [#196](https://github.com/sceny/omarchy-paperclipai/issues/196),
   Panel QA reads every change to `.github/workflows/` and
   `dev/counting-review-check` for a weakened, skipped or narrowed check, and
   sends it back if it finds one.
   Check: pending (#196).

A line marked `pending` has no check yet; the task named there adds it and
changes the line. `test/test_security_rules.py` fails when a line has neither a
check that exists nor a `pending` mark, so the list and `test/` cannot drift
apart.


## Public text of a pull request

`dev/public-text-check` holds the rules in `dev/public-text-rules.json` and
fails the `public-text` check on a pull request whose body, comment, review or
review comment: names the setup (`public-text-environment`: the tools, paths,
test counts and tallies, task numbers, this computer as the place we ran, HTML
comments included); says something is left with no issue reference in its
bullet or paragraph (`open-item-no-owner`, a review note that does not block
included); or names another repository's issue so that GitHub does not link it
(`unlinked-reference`: no owner, or the repository apart from its `#n`). The failure names the text's
URL, the check and the rule. In CI the run log does not print the matched words,
since a log is public; `dev/public-text-check --pr N` run locally prints them. The
author or reviewer edits the text and the check runs again on the edit. Every run reads all the pull request's text
through the API, so a plain comment is read on the next run of any event.
An issue is public text on the same rules: its title, body and comments are read
when it is opened or edited and when a comment on it is written
(`dev/public-text-check --issue N` reads one by hand). Like a comment's, an
issue's run takes effect only once `main` carries the workflow.

- Paperclip is this plugin's product: only the words for the tracker that
  runs our work (`Paperclip task`, `board`, `ticket`, `heartbeat`) fail.
- A pull request that changes the rules may quote their words (`quoted`) in
  its body and commits only, never in a review or a comment.
- A pull request about a tool may name it (`allowed_when_changed`); a pattern
  that catches a product word gets an exception in the rules file and a case
  in `test/test_public_text.py`, which holds a failing example of every class.
- An exception by span (`unless_span`) blanks only the words it matches, so a
  marker elsewhere on the same line still fails.
- An exception by words (`unless_near`) looks at four words either side of
  the match, inside its sentence; a leak within four words of an exempting
  word still passes, and the review reads for it.
- The release notes (`CHANGELOG.md`) are public text too: the private-text
  patterns `public_files` names read them on every run.
- The same rules check the standing texts (`AGENTS.md`, `docs/internals/`) for
  task numbers, dates and the owner's words as history, and for another
  repository's issue that GitHub does not link, in the unit tests
  (`dev/public-text-check --standing`).
- `public-text` is a required status check on `develop`, behind two gates that
  both hold admins too: branch protection (`enforce_admins` on) and the
  repository ruleset `develop requires public-text` (its only bypass actor is the
  deploy key that the `release` run pushes with). A direct push to `develop` is
  refused, so the `release` workflow posts a `public-text` success status on the
  commit it pushes to `develop` (a push to `main` has no pull request text).
- The checker is the same file as in `sceny/omarchy-devices`, and the rules
  differ only in each repository's own lines (`LOCAL_RULES` in the checker:
  the repository's name, the `paperclip` pattern, the plugin id in the path
  exceptions, `test/` against `tests/`). A change to a class goes to both
  repositories. The `test` job fails when they drift
  (`dev/public-text-check --twin`): it passes when they match the other
  repository's `develop` or the head of one of its open pull requests, so the
  pair lands one pull request at a time.
- The checker runs from the pull request's own tree, not from the base. Its
  rules let a pull request that changes them quote their words, which only that
  tree's rules allow; a change to the checker alone differs from the twin and
  fails the `test` job. `counting-review` has no twin, so it runs from the base.

## A review that counts: `counting-review`

The rule in *Checks* of `AGENTS.md` is enforced by `dev/counting-review-check`,
run by `.github/workflows/counting-review.yml`. It is a required status check on
`develop` in the ruleset `develop requires public-text`, next to `public-text`.

- It runs on a pull request into `develop` when it is opened, edited,
  synchronized or reopened, on each review of one that is submitted, edited or
  dismissed, and on a merge group. A merge group's run reads the pull request its
  queue branch names (`gh-readonly-queue/develop/pr-<n>-<base sha>`), with its
  reviews as they stand when the merge is asked for.
- The run takes `dev/counting-review-check` from the base: it checks out the
  pull request's base commit, so a pull request cannot change the check that
  judges it. The release run takes the check from `develop` for the same reason.
- It passes on a review that is `COMMENTED` or `APPROVED` (not dismissed or
  pending), on the pull request's head commit, submitted after that head's last
  commit, whose first line is a session line naming a session other than the
  pull request's. The pull request's own first line must be a session line.
- A merge that skips the queue (`gh pr merge`) needs the same green status on
  the head, so it passes through the same check.
- A review does not clear a `pull_request` run that failed before the review was
  posted: that run stays red, and the queue counts it. The *Checks* procedure in
  `AGENTS.md` re-runs the failed `pull_request` runs of `counting-review` and
  `public-text` on the head before the queue is asked.
- The `release` run's sync of `develop` pushes a merge commit with the deploy
  key, which skips the merge queue, so no pull request run checks it. The publish
  job therefore checks the rule first, on the pull request into `main` that
  brought the commit (`dev/counting-review-check --commit`), before it tags or
  publishes anything; the sync then posts the `counting-review` status on the
  commit it pushes to `develop`. A pull request into `main` without a review that
  counts stops the release.
- `test/test_counting_review.py` holds one fixture per case in
  `test/fixtures/counting-review/`: no review, a review on an older head, one
  submitted before the head's last commit, the same session, no session line,
  a body without one, a dismissed review, and a counting review.

## Required checks on `main`

The ruleset on `main` requires `check`, `public-text` and `test`
on every pull request into it. Merge commits are the only merge method, and
force pushes, deletions and bypasses are refused. The names are job ids: `check`
is the `release` workflow's job for a release pull request.

A pull request runs the workflow files of its own head, so a `fix-X.Y.Z` branch
cut from `main` has none of these checks while `main` has no workflow files. Until
that is fixed ([#92](https://github.com/sceny/omarchy-paperclipai/issues/92)), take
`.github/` from `develop` into the fix branch before its pull request is opened.

## Regression in the rig

Panel QA runs the whole plugin in the sandbox, on the candidate: the head of
`develop` after the release pull request is merged, by its full SHA. The
command is the one shared with Devices, run from a checkout of
`sceny/omarchy-devices`:

```bash
dev/regression <sha> --repo sceny/omarchy-paperclipai
```

It reads `dev/regression.json` at that commit: the checks script
(`dev/regression.sh`), the sandbox steps (the tests, `dev/rig ci` and the
script), and the rows the owner judges.
It runs `dev/sandbox run` with those steps and writes the record from what they
measured. Exit 0 is PASS, 1 is FAIL, 2 is NOT PASS (rows not yet checked).
An agent starts it as a transient systemd user unit, never as a plain or
`setsid` background command (`docs/internals/development.md`, *A long run from
an agent session*).

The tests run, `dev/rig ci` runs its checks, and the script runs with a rig up
and writes its rows under `$SANDBOX_OUT`, which the run brings out as data.
While writing or debugging the script, a `dev/sandbox dev start --repo
sceny/omarchy-paperclipai` session on a checkout of that SHA does the same
interactively; the record is the `run`.
Every feature gets
one pass or fail against its rule in `AGENTS.md`, not only what changed: the
bar mark and count, each panel list and its filter cards, a row opening its
item, snooze and focus, notifications, the setup, service and doctor scripts.

The rig has its own HOME, shell and throwaway instance (`README.md`, *Testing
the plugin*), in a container with no network. Nothing runs against the owner's
desktop or their instance. The
panel is looked at, not only measured.

The record is a document on the release task:

| Feature | Rule (AGENTS.md) | How checked | Pass/fail | Evidence |
|---|---|---|---|---|
| Panel: filter cards | 2, the instance is the truth | `dev/rig seed`, click each card, `dev/rig screenshot` | pass | `filter-1.png`..`filter-3.png` |

- *Rule* names the rule by its number.
- *How checked* is a command or IPC call someone else can repeat.
- *Evidence* is a screenshot, a log line or a test name, from the sandbox's rig only.
- A fail is a GitHub issue, fixed on `develop`, and the row is checked again
  on the new head. A release does not go with a fail.
- An earlier regression's pass carries forward for unchanged code only when the
  trees are byte-identical (`git rev-parse <sha>^{tree}`) and the scripted suite
  passed on the candidate; otherwise that row is run again.

### Needs the owner's setup

What the rig cannot judge goes in a separate list on the same document, not in
the record as a pass: the owner's own notification daemon and Do Not Disturb
settings, their bar and monitors, a board token on a real remote instance, the
web app window in their browser.

| What | Why the rig cannot | What the owner does | Result |
|---|---|---|---|

The list also holds every open issue with the label `needs-owner-setup`
(`gh issue list --label needs-owner-setup --state open`), one row each with
its link. That label marks a check that only a real Omarchy session can run;
put it on the issue when you file one. The row comes from the issue, not from
the regression, so a fix verified only headless does not reach `main` without
its real-session check asked for. After the owner's go, each such issue is
closed with the result commented, or stays open, for the next list, if it was
not run.

The plugin manager sends the list to the owner as one request (*The owner's
request*) that says exactly what to do and why. An item stays open until the
owner has done it or waived it, and the go waits for it.

## Cold install and upgrade

Both are rows of `dev/regression.sh`, measured in the sandbox on the candidate's
SHA with the rest of R3. The upgrade starts from the tag that is live now
(`git tag`, the latest `vX.Y.Z` on `main`).

**Cold install.** The sandbox's rig starts with an empty HOME, no state directory, no
token and none of the plugin's skills: that is a cold computer. Run
`omarchy-paperclip-setup` in it. Every step finishes by itself or stops at the
user's one step, and no package is asked for twice. Each step is a row with its
evidence, and what the rig cannot prove goes on the *needs the owner's setup*
list.

**Upgrade.** `dev/regression.json` asks for the live tag (`"upgrade_from":
"live-tag"`), so `dev/regression` gives the run the commit of the latest
release as a second read-only archive (`dev/sandbox run --base`), and the script
finds its tree in `$SANDBOX_BASE`. The script installs it as a user does
(`dev/rig install --tree`), restarts the shell, and has that release's own panel
snooze through its IPC, so its own writer leaves the state. Then `dev/rig
upgrade` puts the candidate on the package repo as its next commit and runs
`omarchy plugin update --yes`, the user's upgrade, and the shell is restarted.
The rows: the live tag installs at its version; it writes a one-hour snooze;
the upgrade lands the candidate's version; the upgrade and the candidate's
start leave the state's bytes as they were; the candidate's `snooze get` prints
them and its panel reads the snooze (`focus` with Omarchy awake answers the
mode and writes nothing). A run without the base fails the upgrade row. Then
`dev/loaded-code` checks that the shell answers over IPC with the installed
files: a QML error takes the whole widget off the bar, and it can be logged
after a quick log check has already passed.

The rows *Snooze from the v0.2.0 fixture* and *Snooze read is not a write* read
`test/fixtures/snooze-v0.2.0.json`, the state the v0.2.0 writer made, and are
kept while users may still hold it.

Each result is a row of the regression record.

## Security review of the release

Every release, patch included, gets a pass over the whole plugin against its
threat model (`docs/security.md`), with `git diff <last-tag>..<candidate>` on
top. The task opens with the regression, when the release branch is prepared,
and the verdict is given on the candidate once the regression has passed. The
review goes beyond the per-pull-request list, which is assumed already run: it
looks for faults nobody has met yet. It traces untrusted input through the
whole code path, unchanged code included.

The attackers:

- Another local user or process: `/proc`, file modes in the state directory,
  ports on `127.0.0.1`, the session D-Bus, logs.
- Text from the instance, written by a person or an agent: titles, details,
  names and urls, wherever the plugin shows, passes or stores them, and every
  input of an AI session the plugin opens.
- The token: where it is read, where it is sent, what could redirect it.
- A listener or server on the other end of a request: a redirect, a huge
  answer, a slow one, a loopback port another user holds.
- Supply chain and CI: packages, workflows, copied skills.
- Data on disk and in logs: caches, temporary files, repair logs, retention.
- Input with no size or time limit: a cap before the shell, a bound on
  processes.
- Work at rest: the panel closed, hidden or folded.

- A finding is reproduced where possible.
- Every finding gets a search for the same class across the plugin, and its
  class is named by the platform call that does the harm (*Every pull
  request*), not by the finding's words.
- An earlier verdict carries forward for unchanged code only when the trees are
  byte-identical (`git rev-parse <sha>^{tree}` of the reviewed commit and of the
  candidate give the same hash) and the scripted suite passed on the candidate.
  Otherwise that code is read again.
- An unfixed vulnerability stays off public GitHub (issues, commits, pull
  request text) until its fix is released.
  Its task gets a neutral title, because the workspace branch is named from
  the task's title.

The verdict is a document on the release task: pass, or findings with file
and line. Findings are fixed on `develop`; a fix changes the candidate, so the
changed head is regressed again where the fix reaches.

A FAIL from the Plugin Security Reviewer rejects the candidate. It is fixed and
re-reviewed on the new head, or the release does not happen. Nobody downgrades
or waives it; only the owner can.

When anyone outside finds a security issue in a released version, the Plugin
Security Reviewer writes on the release task why the review missed it and what
class is added to the threat model and to the per-pull-request list above.

## The owner's request

The owner is asked for the owner's-setup checks and the go once per release,
and only when nothing an agent can check is left open. This is the standing
rule for every release closing, not for one version.

- **One exact SHA.** Every agent check of the release (the pull-request
  reviews, the full regression, the cold install, the upgrade,
  the security review) has passed on the same candidate SHA. The request
  names that SHA.
- **A new commit voids.** A commit on the candidate voids every check and any
  open request. The checks run again on the new head before anyone asks.
- **The owner's machine runs the SHA.** Before the request, its plugin folder
  is at the SHA (`git rev-parse HEAD` in it) and the shell is restarted after
  the folder changed (`omarchy-restart-shell`; a rescan does not reload a
  loaded plugin), and the panel answers over IPC: `dev/loaded-code <plugin
  folder>` exits 0 on the owner's machine. Plugin DevOps does this, never a
  command the owner pastes and runs.
- **A back date.** The folder stays on the candidate only while the request
  is open, and never past the back date the request names: 3 days after the
  request unless the release task sets another. The request says the folder
  is pinned to the SHA and until when. While it is pinned, `follow-develop`
  skips it and the owner sees none of `develop`'s changes.
- **Back to `develop`** (R8) on the first of: the go, a no, the back date,
  or the owner asking for `develop`'s changes. Plugin DevOps does it the same
  way: folder, restart, `dev/loaded-code`, so `dev/follow-develop` follows it
  again. Back on `develop` before the go, the request is void and a new one
  waits for the folder on the candidate again.
- **Once, with every item.** The request holds the regression record, the
  security verdict and the whole *needs the owner's setup* list. The owner
  installs and runs nothing; they only use their desktop and answer.

## The owner's go

The owner answers go or not for this release on that request.

- Until the go, nothing is merged into `main`, tagged or released.
- A go covers one release. The next release asks again.
- An urgent fix for users is a release: it asks for its own go, with a
  shorter record that names what the fix touches.

The go is recorded on the release status page before anything else. The
environment `release` then waits for the owner's approval on the publish run
(the job reads the develop key only after it), so the approval comes after the
go, never before it.

Then *Releasing* steps 2 and 3 run as written.

## Questions from outside

Replies on an open upstream report, and new issues and pull requests on the
plugin repository, are answered or routed the day they arrive. The plugin
manager runs a daily check over both. An answer that needs the owner goes to the owner through the
chief of staff, once, with a recommendation. A finding from a maintainer is a
fix in the plugin before it is a reply.
