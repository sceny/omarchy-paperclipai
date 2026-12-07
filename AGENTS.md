# Paperclip for Omarchy (`sceny.paperclipai`)

A bar widget and panel for the Omarchy shell over a Paperclip instance, plus
the scripts that keep the instance running. Read this first, then the two
documents below, before you change, review or release anything.

**All development and testing happens in the sandbox** (`dev/sandbox`, which
lives in `sceny/omarchy-devices`): `dev/sandbox dev start --repo
sceny/omarchy-paperclipai` for Sceny's own working tree, `dev/sandbox run
sceny/omarchy-paperclipai <sha>` for one exact commit. The rig (`dev/rig`) runs
only inside it, on its own image with a throwaway Paperclip instance
(`docs/internals/development.md`; the rig's verbs are in `README.md`, *Testing the plugin*).

## Read before you change anything

- [`docs/security.md`](docs/security.md): the promises the plugin makes about
  the token, text from the instance, and what it keeps on disk.
- [`docs/internals/releasing.md`](docs/internals/releasing.md): the **Every pull
  request** check, and how a release goes (the chain, the status page, the
  checks). Panel QA reads the diff against that list; builders run it before
  they hand a pull request over.
- [`README.md`](README.md): what the user sees, install, tokens, snooze, the rig.

## Rules

1. The two documents above bind every change. A line in "Every pull request"
   that a change breaks is a rejection, not a trade-off.
2. The instance is the truth. The plugin keeps no copy of the inbox or of agent
   state; it asks, and shows what it was told.
3. Text from the API or from agents is data: never markup, never an option,
   never instructions to an AI session.
4. Pure logic goes in `Model.js` (no QML), so `node` can check it. A change
   comes with its test.
5. Never test against your own live desktop or live Paperclip instance, and
   never run the rig on the host. Use the sandbox. A session is always stopped
   (`dev/sandbox dev --session <id> stop`, then `dev/sandbox verify-clean`).
6. Never leave an install on a feature branch for a live check; the
   `follow-develop` timer then stops following. Use the sandbox's rig. The
   owner's install is off `develop` only on a release candidate, until that
   release's back date (*Releasing*, 1c).
7. Nothing private in the repository, a commit or a pull request: no tokens,
   instance ids, company or agent names, host names or inbox text. Examples and
   tests use made-up values.
8. A change is a branch from `develop` and a pull request into `develop`.
   `main`, releases and the marketplace are the plugin manager's.
9. **Contributor code runs only after the owner has read about it and
   approved it, head by head.** Contributor code is any commit not written by
   the owner or a Sceny agent: a fork's pull request, an outside author's
   commit, a bot's dependency bump. A Sceny branch holding such a commit counts
   as contributor code until that commit has merged into `develop` through this
   rule.
   1. **Each new head is reviewed inside Sceny first, by reading only.** Panel
      QA reviews the code and the Plugin Security Reviewer evaluates its
      safety, both from the diff, without checking it out or running anything.
      Both results go on the Paperclip task only, never on GitHub.
   2. **Nothing goes on the pull request meanwhile:** no comment, review, label
      or CI approval, until the owner has read both results.
   3. **The owner's go is *Approve workflows to run* on that head.** No agent
      ever presses it. Each new push needs a new approval (the repository
      requires approval for all external contributors).
   4. **After the go, for that head only:** CI runs, and Panel QA runs the head
      in the sandbox (`dev/sandbox run sceny/omarchy-paperclipai <sha>`): its
      tests, the rig check and screenshots. Never in `dev/sandbox dev`, never on
      the host. Then Panel QA posts the review on the pull request. A newer head
      starts again at 1.
   5. **It merges into `develop`** (which reaches the owner's installed copy)
      only after the sandbox run passes on an approved head. Contributor code
      runs nowhere else on this machine; CI runs it on GitHub.

## Checks

```sh
dev/sandbox dev start --repo sceny/omarchy-paperclipai   # prints the session id
dev/sandbox dev sync --tree <this checkout>              # the tracked files in, after every edit
dev/sandbox dev exec -- bash test/run_all.sh             # everything that needs no desktop; non-zero on any failure
dev/sandbox dev rig selftest                             # the rig's own lease and reap logic; no compositor
dev/sandbox dev up                                       # the rig: the plugin end to end, in its own Hyprland
dev/sandbox dev rig check                                # then: seed, restart-shell, ... (see README)
dev/sandbox dev rig exec -- dev/loaded-code <plugin folder>  # after every shell restart: exit 0; 1 means restart the shell
dev/sandbox dev shot NAME; dev/sandbox dev pull --out DIR  # screenshots out, as data
dev/sandbox dev --session <id> stop; dev/sandbox verify-clean     # always
dev/counting-review-check --pr <n>                       # a review that counts on a pull request (GITHUB_TOKEN)
```

`dev/sandbox` is run from a `sceny/omarchy-devices` checkout. `dev sync` refuses
a tree whose `manifest.json` is another plugin's, and takes only tracked files:
`git add` a new file first. With several sessions open, `--session ID` goes
before the verb. A long command needs `--timeout SECONDS` before the verb too
(default 600). Its rig has no `record` verb. The owner looks at
screenshots, never at a live rig.

The `public-text` check runs on every pull request (a required status check on
`develop`): the body, comments, reviews and review comments name no setup of
ours, leave nothing open without an issue and name no other repository's issue
without its owner. Write them so (`docs/internals/releasing.md`, *Public text
of a pull request*); `dev/public-text-check --pr N` (with `GITHUB_TOKEN`)
reads a pull request's text against the rules, `--issue N` an issue's: an
issue's title, body and comments are public text on the same rules.

A review is posted with `gh pr review <n> --comment --body …`, never `gh pr
comment`. Until `main` carries `public-text.yml`, only a review starts
`public-text` on the pull request's head; a plain comment does not.

`develop` merges through a merge queue, so `gh pr merge` is refused. After the
review, wait until `gh pr checks <n> --required` shows the `public-text` run
the review started as finished (seconds): the queue refuses a pull request
while a required check is in progress. If that run failed, edit the review and
wait for the next run. Then merge by adding the pull request to the queue:

```sh
gh api graphql -f query='mutation($id:ID!){enqueuePullRequest(input:{pullRequestId:$id}){mergeQueueEntry{state}}}' \
  -f id="$(gh pr view <n> --json id --jq .id)"
```

An `UNPROCESSABLE` answer that names a check `in progress` means the run is not
finished: add it again when it is. The queue runs `public-text` again when the
merge is asked for, and that run reads every comment and review posted until
then. A pull request whose text fails leaves the queue unmerged: fix the text
and add it again.

A pull request goes into the queue only on a review that counts: by someone
other than its author, submitted before the merge, on the head that merges
(after its last commit). A push after the review voids it; the author's own
reviews never count. Every pull request and review here is posted under one
GitHub login, so the login does not tell them apart: the first line of the
pull request's body and of each review names who wrote it
(`<!-- session:<name> -->`), and a review counts when its name differs from
the pull request's. A review without that line does not count.

The `counting-review` check enforces this rule. It is a required status check
on `develop` (`dev/counting-review-check`, run by `.github/workflows/counting-review.yml`),
so a merge that skips the queue is refused too. It runs on the pull request's
events and, in the merge queue, on the queued pull request, and it passes only
on a review that counts. The release run checks the same rule on the pull
request that brought a commit to `main` before it syncs `develop`. To read the
rule by hand before adding a pull request to the queue:

```sh
gh api repos/sceny/omarchy-paperclipai/pulls/<n>/reviews --jq '.[]|[.submitted_at,.commit_id,(.body|split("\n")[0])]'
gh pr view <n> --json body,headRefOid --jq '[(.body|split("\n")[0]),.headRefOid]'
```

A drill pull request (a test of the queue or the merge) carries no real
change: it changes a scratch file and reverts it in the same drill. A drill
that cannot run without a real change gets that review on the drill head
before the merge is asked for.

## Releasing

Releasing a version to Omarchy is always the owner's call. The steps below run
in order; the detail, the checklist and the record templates are in
`docs/internals/releasing.md`. Stop at a failed check, at a frozen `main`
(step 0) and at the owner's go (step 1d), and report.

- **Every release runs the same chain**, created together at the start
  (`docs/internals/releasing.md`, *The release template*). Three kinds: a
  **minor** (a new feature) and a **patch** (fixes only) are a `release-X.Y.Z`
  branch from `develop`, into `develop`, then the release head into `main`; an
  **urgent** fix (needed by users now, or a maintainer's finding) is a
  `fix-X.Y.Z` branch from `main`, into `main` and then `main` into `develop`,
  only after the owner's go. The chain: prepare (`dev/release-prepare`), the
  review with security check, the regression with the cold install, the
  upgrade and the marketplace check by hand, the release security review, the
  owner's machine on the candidate, the owner's go, then merge, tag and
  publish. All of them stay in every kind; a new commit on the candidate runs
  them again on the new head.
- **The go request is one status page** with every pre-go check and its
  verdict on one candidate SHA (`docs/internals/releasing.md`, *The release
  status page*). The owner is asked only when it reads PASS for all of them
  on that SHA; a row on another SHA counts as not done.
- **Findings from outside become classes.** A fault the marketplace's
  maintainer or a security report finds is fixed as its class, with a test or
  lint that fails the build (`test/test_private_text.py`: private text on argv,
  the clipboard), and its line in the per-pull-request review list
  (`docs/internals/releasing.md`). The `marketplace-check` job runs the
  marketplace's own checks on every pull request into `main`, so a finding
  reaches us before the bots'.
- **A class is named by its mechanism, before the fix.** When a finding
  arrives, ours or from outside, its fix starts with the platform call that
  does the harm and the test that bans that call, checked against the source
  of the Qt, Quickshell and Paperclip versions users run now. A class drawn
  from the last finding's words catches only that case; one drawn at the call
  catches the next variant.
- **Every pull request gets the regular review with a security check**
  (Panel QA, one reviewer): the list in `docs/internals/releasing.md`, *Every
  pull request*. A finding blocks the pull request.
- **A release closes with** a full regression in the rig (a regression
  record; what the rig cannot judge, and every open `needs-owner-setup`
  issue, goes on a *needs the owner's setup* list),
  a cold install and an upgrade from the live tag, the marketplace check by
  hand on the candidate, and the Plugin Security Reviewer's review: the whole
  plugin against its threat model plus `last-tag..candidate`, every release. A
  FAIL rejects the candidate (`docs/internals/releasing.md`).
- **Questions from outside are answered the same day:** the maintainer's
  comments on a marketplace issue, and any open upstream report, are answered
  or routed to their owner on the day they arrive (the plugin manager's daily
  check).
- **The hold on `develop`** (`docs/internals/releasing.md`, *The release hold*):
  the release manager runs `dev/release-hold set` once the release-prepare pull
  request is approved and green, lands it with `dev/release-hold fix <pr>`, and
  runs `dev/release-hold lift` after step 3 or when the release is called off.
  While it is set, the merge queue and pushes refuse every update to `develop`,
  except the one pull request named by `fix <pr>`, which lands while the lock is
  down for that merge. Every fix to the candidate during steps 1a to 1c goes
  through `fix <pr>`.

0. **Check the freeze.** Each open `marketplace-review` issue here points to a
   marketplace issue, and that issue says whether its review is still open:

   ```bash
   gh issue list --label marketplace-review --state open --json number,body \
     --jq '.[] | "\(.number) \(.body | capture("omacom/omarchy-plugin-marketplace#(?<n>[0-9]+)").n)"' |
   while read -r ours theirs; do
     echo "#$ours -> omacom/omarchy-plugin-marketplace#$theirs $(gh issue view "$theirs" \
       --repo omacom/omarchy-plugin-marketplace --json state -q .state)"
   done
   ```

   `OPEN`: a review is in progress and `main` is frozen: say so and release
   nothing. `CLOSED`: the two are out of sync; read the marketplace issue's
   last report, comment the outcome on ours and close it. No output: nothing
   is under review.
1. **Pick the version**: a new feature raises Y (`0.2.0` → `0.3.0`), fixes
   alone raise Z (`0.2.0` → `0.2.1`).
   **Prepare on a branch from `develop`** with `dev/release-prepare X.Y.Z`: it
   creates `release-X.Y.Z`, turns `## Unreleased` in `CHANGELOG.md` into
   `## X.Y.Z — YYYY-MM-DD`, sets `"version": "X.Y.Z"` in `manifest.json` and
   commits both; it refuses a version already tagged. Then write the section:
   *Highlights* (a few lines on the big things), the groups the entries need
   (*Security*, *Fixes*), and *Upgrading* when a setting or a default changes.
   Pull request into `develop`, `test` green, merged.
   The candidate is the head of `develop` once that pull request is merged.
   The security review task opens with the regression, when the release branch
   is prepared.
   Steps 1a to 1c run on it before anything touches `main`; the status page
   holds their verdicts on that SHA.

1a. **Regression and install checks** (`docs/internals/releasing.md`): the full
   regression in the rig, a cold install, an upgrade from the live tag, and the
   marketplace check by hand on the candidate. Every failure is fixed on
   `develop` and the checks run again on the new head.
1b. **Security review** by the Plugin Security Reviewer, after the regression
   has passed: the whole plugin against its threat model, every release, plus
   `last-tag..candidate`. A FAIL rejects the candidate: it is fixed and
   re-reviewed on the new head, or the release does not happen; only the owner
   can waive it.
1c. **Bring the owner** the status page: the regression record, the security
   verdict and the *needs the owner's setup* list, in one request, once, with
   every item, only after every agent check (review, full regression, cold
   install, upgrade, marketplace check, security review) passed on **one exact
   candidate SHA**. The request names that SHA. A new commit on the candidate
   voids every check and any open request: they run again on the new head
   before anyone asks. Before the request the owner's machine runs that SHA
   (folder at the SHA, shell restarted after), put there by Plugin DevOps,
   until a back date the request names (3 days after it unless the release
   task sets another). The request says the folder is pinned and until when.
   Plugin DevOps puts it back on `develop` the same way on the first of: the
   go, a no, the back date, or the owner asking for `develop`'s changes; back
   before the go, the request is void. The owner is not asked to
   install, paste or run anything (`docs/internals/releasing.md`, *The owner's
   request*).
1d. **The owner's go, for this release.** Nothing touches `main` (a merge, a
   tag, a release) and nothing is filed on or edited in the Omarchy marketplace
   before the owner has said go for this release, after 1c. A go for one
   release is not a go for the next; an urgent fix for users needs its own.
2. **Merge the release head into `main`.** `dev/release-head X.Y.Z` makes
   `release-head-X.Y.Z`: one commit on `origin/main` whose tree is
   `origin/develop`'s (*The release head* in `docs/internals/releasing.md`).
   Push it and open a pull request titled *Release X.Y.Z* into `main`
   (`gh pr create --base main --head release-head-X.Y.Z`). Its tree equals the
   candidate's before the merge, CI green, merged with a merge commit, never
   squashed (a single-parent commit on `main` fails the `release` run after it
   tags). The `check` job of the `release` workflow fails while the version in
   `manifest.json` is already tagged or has no CHANGELOG section with entries.
   The `marketplace-check` job runs the marketplace's own validation and
   security baseline on the same head and fails where its bots would
   (`docs/internals/releasing.md`).
3. **The `release` workflow tags and publishes** when the merge lands on
   `main`: it tags the merge commit `vX.Y.Z` and publishes the release with
   that CHANGELOG section as its notes. It brings `develop` level with `main`:
   a fast-forward, or after a release head a merge commit of `main` into
   `develop` that the run makes and pushes. Its publish job waits in
   environment `release` for the owner's approval, given only after the go is
   on the release status page.
   Check it ran (`gh run list --workflow release --limit 1`,
   `gh release view vX.Y.Z`). If it failed, do what it does by hand:

   ```bash
   git tag -a vX.Y.Z -m "Paperclip X.Y.Z" origin/main && git push origin vX.Y.Z
   gh release create vX.Y.Z --title "Paperclip X.Y.Z" --notes-file notes.md --verify-tag --latest
   ```

   A back-merge of `main` into `develop` made by hand is on a branch named
   `merge-main-X.Y.Z-into-develop`, never a task's branch (`docs/internals/releasing.md`,
   *The release head*).

4. **Request the marketplace review** (`omacom/omarchy-plugin-marketplace`)
   once the release is published and the owner has said go for the request
   (1d), with the text below as it stands. It is filed from a session, not
   from CI (CI cannot open issues in another repository). Paperclip is not
   listed yet, so this is the plugin submission form, not the verify form
   (the marketplace's `SUBMISSION.md`): the owner confirms the five checklist
   statements and sees the title and body before the issue is created. Take
   the category and the one to three tags from the lists in `SUBMISSION.md`,
   exactly as written there.

   ```bash
   cat > /tmp/paperclip-submission.md <<EOF
   ### Repository URL

   https://github.com/sceny/omarchy-paperclipai

   ### Category

   <one category from SUBMISSION.md>

   ### Tags

   <one to three tags from SUBMISSION.md>

   ### Suggest a missing tag

   _No response_

   ### Maintainer notes

   _No response_

   ### Submission checklist

   - [x] The repository is public and contains installation and removal instructions.
   - [x] I have documented the plugin license and any external dependencies.
   - [x] I confirm that I own or have permission to submit this plugin and its preview assets.
   - [x] The plugin does not overwrite user configuration without explicit consent.
   - [x] I understand that approval is for listing and is not a security review.
   EOF
   gh issue create --repo omacom/omarchy-plugin-marketplace --title "[Plugin]: Paperclip" --body-file /tmp/paperclip-submission.md
   ```

   Once the plugin is listed, this step is the *Verify and publish a newer
   upstream commit* form instead, with plugin id `sceny.paperclipai` and the
   full SHA of the current head of `main`.

   Then open the tracking issue here, labelled `marketplace-review` (create the
   label the first time), with the marketplace issue and the commit under
   review in its body:

   ```bash
   gh issue create --label marketplace-review \
     --title "Marketplace review: omacom/omarchy-plugin-marketplace#<n> (vX.Y.Z)" \
     --body "Marketplace: omacom/omarchy-plugin-marketplace#<n>
   Commit under review: $(git rev-parse origin/main)"
   ```

   Status notes (bot reports matched, the maintainer's requests) go on that
   issue as comments, never into commits.

   Then report to the owner: the release link, the marketplace issue, the
   tracking issue, and that `main` is frozen.
5. **Freeze `main` while the marketplace issue is open** (the check is step 0).
   The marketplace checks, reviews and publishes one exact commit, and refuses
   to publish when `main` moved after its checks. Merge nothing into `main`
   meanwhile; work keeps landing on `develop`. The freeze ends when the
   marketplace closes its issue; the freeze check then finds the two out of
   sync and syncs them.
6. **If `main` moves during the freeze anyway:** edit the submission issue
   (every edit makes the bots check the current head of `main`; the submission
   form has no commit field), wait until both bot reports (validation and
   security baseline) name the new commit, tell the maintainer in a comment
   which commit is ready and whether the reported capabilities changed, and
   put the new commit on the tracking issue.

## File map

| Path | What it is |
| --- | --- |
| `manifest.json` | plugin id, entry points, version |
| `Service.qml` | the one data source: runs the scripts, holds the report, raises notifications |
| `Panel.qml` | the bar widget and the panel |
| `PaperclipMark.qml` | the mark drawn on the bar and in toasts |
| `Model.js` | pure logic: filters, counts, notification diffs, labels |
| `bin/omarchy-paperclip-status` | the probe: reads the API, prints one JSON report; `--redacted` for AI-session input |
| `bin/omarchy-paperclip-inbox` | the writer: dismiss, snooze, retry, clear failed |
| `bin/omarchy-paperclip-service` | start, stop and check the instance |
| `bin/omarchy-paperclip-setup` | first-run setup |
| `bin/omarchy-paperclip-doctor` | build the bundle, repair, hand the rest to an AI session |
| `bin/omarchy-paperclip-agent` | open the AI session over a directory |
| `bin/omarchy-paperclip-notify` | raise one desktop notification; the words arrive on stdin and leave over D-Bus |
| `bin/omarchy-paperclip-open` | open the web app or a page in it |
| `bin/omarchy-paperclip-webapp` | create and raise the web app window |
| `bin/omarchy-paperclip-snooze` | read and write the snooze state |
| `bin/omarchy-paperclip-skills` | install the Paperclip skills for the user |
| `lib/common.sh` | helpers every script sources: instance, CLI, state directory |
| `skills/` | Paperclip agent skills, copied unchanged from upstream, and the doctor skill |
| `dev/rig` | the isolated end-to-end rig (`dev/rig.d/` holds its parts) |
| `dev/follow-develop` | the timer script that keeps installs on `develop` |
| `dev/loaded-code` | exit 0 when the running shell has the plugin's IPC functions; 1 means restart the shell |
| `dev/sync-skills` | refresh `skills/` from an upstream checkout |
| `dev/release-prepare` | make the release branch: version and CHANGELOG section |
| `dev/develop-sync` | the `release` workflow's commit that brings `develop` level with `main` |
| `dev/release-hold` | the hold on `develop`: the lock's set, fix, lift and status |
| `dev/release-notes` | the `release` workflow's reading of the version and its CHANGELOG section |
| `dev/marketplace-check.mjs` | the marketplace's own checks on one commit |
| `CHANGELOG.md` | what's new, each version's notes |
| `test/` | the checks; `test/run_all.sh` runs them |
| `docs/security.md` | what the plugin promises |
| `docs/internals/development.md` | the sandbox: sessions for your own tree, runs of one exact commit |
| `docs/internals/releasing.md` | the per-pull-request check, the release chain and its checks |
| `assets/` | images |
