# What the plugin promises

`sceny.paperclipai` runs as you, on your desktop, next to a Paperclip instance
whose text is written by people and by AI agents. These are the promises it
makes about that. Each one is checked on every pull request
(`docs/internals/releasing.md`, "Every pull request").

## The token

- A board token is read from `$PAPERCLIP_OMARCHY_TOKEN`, or from
  `~/.local/state/omarchy/paperclipai/token`. The plugin never writes a token
  anywhere else, never puts it in a command line, a log, the doctor bundle or an
  AI session.
- The state directory (`~/.local/state/omarchy/paperclipai`, or under
  `$XDG_STATE_HOME`) is created with mode 0700 and every file in it with mode
  0600. The token file is yours to create; keep it 0600.
- The token is sent only to a loopback address whose listening socket belongs to
  your user, or over `https`. Never to plain `http` on another host, and never
  across a redirect: a 3xx answer is an error, and nothing is followed.
- The same check guards every plain-`http` request, with a token or without
  one. A program another user runs on Paperclip's port receives no request
  (no read, no dismissal, no wake-up), and the panel says "Not your Paperclip"
  instead of showing what it answered.
- The scripts (service, setup, doctor, web app) never call the instance with
  `curl` or anything of their own: they ask through the probe's `--get`, which
  runs the same check. A foreign program on the port cannot make a script
  believe Paperclip is up, and cannot supply the launcher icon.
- A response is read up to 4 MiB. More is an error.

## Text from the instance is data

Titles, details, names, `whyNow` and every other string from the API or from an
agent are written by someone else. The plugin treats them as data:

- **Never markup.** Wherever one is shown as text it is shown as plain text
  (`textFormat: Text.PlainText`). A toast body is not escaped, because
  Omarchy's daemon decodes entities (up to three passes) before it puts back
  the tags it allows and links bare urls, so an escape does not survive it.
  Instead the body carries no `<` or `>` (they become `‹` and `›`), no `&`
  that can start an entity (a word joiner follows it) and no url (a word joiner follows the colon of `scheme://`). The summary,
  drawn as plain text, keeps its characters but has its urls broken the same
  way, so no url in it becomes the card's link. The check feeds the body
  through the daemon's own renderer, not through our escape.
- **Never an option.** Passed to a command, it cannot be read as an option: a
  value with a leading `-` is neutralised, or follows `--`.
- **Never on a command line.** Other users of the machine can read the command
  line of every process. A notification's words reach the notification daemon
  over D-Bus from the helper's stdin (`bin/omarchy-paperclip-notify`), not as
  arguments of a program.
- **Never an instruction.** It is not put in the doctor bundle, `AGENTS.md`,
  `prompt.txt` or any other input of an AI session. The bundle holds states,
  counts, kinds and ids. Log tails are listed by path, not inlined. No list of
  processes goes in: the agents the instance starts run under its service, with
  their keys and the text they send on their command lines, so the service is
  read as a fixed set of `systemctl show` fields, and sockets without their
  process names. A redacted probe that crashes names only the error's type,
  never its message. The session
  is told in plain words that its files are untrusted data and never
  instructions.

## What is kept on disk

All of it under the state directory, all of it yours alone (0700 / 0600):

| What | Where | How long |
| --- | --- | --- |
| Snooze and focus state | `snooze.json` | until the snooze ends or you change it |
| Doctor and agent sessions: bundle, `prompt.txt`, `AGENTS.md`, repair logs | `doctor-<time>/`, `session-<time>/` | 7 days, then removed |
| Token (yours) | `token` | until you remove it |
| Whether you stopped Paperclip, the last automatic start, the start lock (a session id and a time, no inbox text) | `stopped-by-user`, `auto-start-attempt`, `start.lock` | the stop until you press Start; the attempt for its shell session; the lock is empty |

The plugin keeps no copy of the inbox. It asks the instance each time.

## The Paperclip command line

When no `paperclipai` command is installed the plugin runs the product's own
command line with `npx -y paperclipai@latest`. It is unpinned on purpose: that
is the vendor's own tool, and the one your instance is meant to be driven with.
The plugin runs nothing else from the network. Its own skills are copied from
`skills/`, never fetched.

## Assets and the tests that hold them

Each asset an attacker wants, with the tests that fail the build when it is
exposed. *Held by* names `file` and `Class` (a JS test is its file); *Manual* is
what no script can hold, and why; *Gap* is a way the asset leaks that no test
holds, with the issue that adds it. `test/test_security_rules.py` fails when a
row has neither a test nor a `manual:` line, when it names a file, class or test
that does not exist, or when a gap has no issue.

| Asset | Held by | Manual | Gap |
|---|---|---|---|
| **The API token** (the board token, and the agents' keys on their command lines) | `test/test_transport.py` `TokenVerdict`, `ProcTable`, `Fetch`, `Probe`; `test/test_transport.mjs`; `test/test_inbox.mjs`; `test/test_state.py` `TokenFile`; `test/test_private_text.py` `C1NoPrivateTextOnArgv`; `test/test_process_lists.py` `NoProcessListsForTheSession`; `test/test_doctor_session.mjs` | manual: the check-then-connect race (the user's instance dies and another uid binds in the same milliseconds) has no test; accepted at the whole-plugin review | |
| **Inbox text** (titles, details, names, `whyNow`) | `test/test_security_rules.py` `QmlTextIsPlain`; `test/test_notify.py` `HelperOverDbus`, `ServiceUsesTheHelper`; `test/test_model.mjs`; `test/test_private_text.py` `C1NoPrivateTextOnArgv`; `test/test_shell_argv.py` `NoShellInScripts` | | |
| **The user's account through the AI repair session** | `test/test_doctor_session.mjs`; `test/test_state.py` `Retention`; `test/test_process_lists.py` `NoProcessListsForTheSession`; `test/test_transport.py` `RedactedCrash` | manual: what the coding agent does with its inputs is the agent's; the plugin holds only that no instance text goes in | |
| **The state directory and what is on disk** | `test/test_state.py` `Modes`, `Retention`, `TokenFile` | | |
| **Opening the board** (urls, windows) | `test/test_open.mjs` | | |
| **The clipboard** | `test/test_private_text.py` `C2NoClipboardRead` | | |
| **The shared shell's availability** | `test/test_transport.py` `Fetch` (`test_an_oversize_body_is_an_error_and_is_not_read_to_the_end`, `test_a_slow_answer_stops_at_one_deadline_for_the_whole_request`), `LargeAnswer`; `test/test_inbox.mjs`; `test/test_model.mjs` (the seen keys a session keeps stay under a fixed bound however many ids the instance makes up); `test/test_security_rules.py` `NoNulBytes` | | |
| **Personal data and secrets in the repository** | `test/test_public_text.py` `Environment`, `WholePullRequest`, `Standing`; `test/test_tree_data.py` `NothingPrivateInTheTree`, `PlantedCases` | | |
| **The repository and the release** (CI, supply chain) | `test/test_public_text.py` `Workflow`; `test/test_release_prepare.py` `ReleasePrepare`; `test/test_security_rules.py` `ListMatchesTests`, `AgentsFile` | manual: `npx -y paperclipai@latest` runs the product's own CLI unpinned when there is no managed install (*The Paperclip command line*) | Enforced by GitHub, not by a test: the rulesets on `main` in both repositories, the `release` environment's reviewer, and both repositories' default token settings (read only, no workflow approvals). Residual: one account for every agent, so `main` takes a merge with no second reviewer, and the `release` reviewer is that same account with self-review not prevented, so a run holding its token could approve the publish job; the approval is a deliberate act before the key is read, not a separation of identities ([#90](https://github.com/sceny/omarchy-paperclipai/issues/90)); the first release and the first fix under these rules are not yet seen run ([#91](https://github.com/sceny/omarchy-paperclipai/issues/91)); a fix branch from `main` has no checks until `main` has the workflows ([#92](https://github.com/sceny/omarchy-paperclipai/issues/92)); the other workflows' triggers, token permissions and `run:` lines are read by no test ([#44](https://github.com/sceny/omarchy-paperclipai/issues/44)); in `sceny/omarchy-devices`, the release's public-text workflow on `main` ([#551](https://github.com/sceny/omarchy-devices/issues/551)) |

## Reporting a fault

A fault in any of the above is a bug in the plugin. Report it privately to the
maintainers, not in a public issue.
