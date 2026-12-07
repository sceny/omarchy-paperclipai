// The write path, against a Paperclip that only exists for this test.
//
//   node test/test_inbox.mjs
//
// A stub HTTP server stands in for the instance, so every call the plugin can
// make — and every refusal the real server can answer with — is exercised
// without touching anybody's inbox. What is pinned here:
//
//   * the exact body a retry sends, because the server refuses a retry that
//     tries to change its own execution context;
//   * that a refusal comes back as the server's own sentence, not as silence;
//   * that `retry-all` is capped, sequential, and reports both halves.
//
// Prints one line per group and exits non-zero on the first failure.

import assert from "node:assert/strict"
import http from "node:http"
import { spawn } from "node:child_process"
import { fileURLToPath } from "node:url"
import path from "node:path"
import fs from "node:fs"
import os from "node:os"

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)))
const script = path.join(root, "bin", "omarchy-paperclip-inbox")
const COMPANY = "co-1"

// Every request the stub saw, in order, so a test can assert on the body.
let seen = []
// path -> { status, body } or a function(request) -> { status, body }
let routes = {}

function key(method, url) {
  return method + " " + url.split("?")[0]
}

const server = http.createServer((request, response) => {
  let raw = ""
  request.on("data", (chunk) => { raw += chunk })
  request.on("end", () => {
    let body = null
    if (raw) {
      try {
        body = JSON.parse(raw)
      } catch {
        body = raw
      }
    }
    const record = { method: request.method, url: request.url, body: body }
    seen.push(record)
    let route = routes[key(request.method, request.url)]
    if (typeof route === "function") route = route(record)
    if (!route) {
      response.writeHead(404, { "content-type": "application/json" })
      response.end(JSON.stringify({ error: "No stub for " + key(request.method, request.url) }))
      return
    }
    response.writeHead(route.status, { "content-type": "application/json" })
    response.end(route.body === undefined ? "" : JSON.stringify(route.body))
  })
})

await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve))
const base = "http://127.0.0.1:" + server.address().port

// Run the script and return every JSON object it printed, in order. The last
// one is the result; anything before it is progress.
function run(...args) {
  return new Promise((resolve, reject) => {
    const child = spawn("python3", [script, ...args, "--api-base", base, "--timeout", "5"],
                        { stdio: ["ignore", "pipe", "pipe"] })
    let out = ""
    let err = ""
    child.stdout.on("data", (chunk) => { out += chunk })
    child.stderr.on("data", (chunk) => { err += chunk })
    child.on("error", reject)
    child.on("close", (code) => {
      const lines = out.split("\n").filter((line) => line.trim() !== "")
      let parsed
      try {
        parsed = lines.map((line) => JSON.parse(line))
      } catch (error) {
        reject(new Error("unparseable output: " + out + err))
        return
      }
      resolve({ code: code, lines: parsed, last: parsed[parsed.length - 1], stderr: err })
    })
  })
}

async function group(name, body) {
  seen = []
  routes = {}
  await body()
  console.log("ok - " + name)
}

function attentionFeed(items) {
  return {
    status: 200,
    body: {
      companyId: COMPANY,
      totalCount: items.length,
      countsBySourceKind: { failed_run: items.filter((i) => i.sourceKind === "failed_run").length },
      items: items
    }
  }
}

function failedRunItem(n) {
  return {
    sourceKind: "failed_run",
    subject: {
      kind: "run", id: "run-" + n, title: "Kai run failed",
      metadata: { agentId: "agent-" + n, issueId: "issue-" + n }
    },
    dismissalKey: "attention:run:run-" + n,
    activityAt: new Date().toISOString()
  }
}

// ----------------------------------------------------------------- the verbs

await group("dismiss and restore are one call each, and reversible", async () => {
  routes["POST /api/companies/" + COMPANY + "/inbox-dismissals"] = { status: 201, body: { ok: true } }
  routes["DELETE /api/companies/" + COMPANY + "/inbox-dismissals/attention%3Arun%3Ax"] =
    { status: 204 }

  const cleared = await run("dismiss", "--company", COMPANY, "--item-key", "attention:run:x")
  assert.equal(cleared.code, 0)
  assert.equal(cleared.last.ok, true)
  assert.deepEqual(seen[0].body, { itemKey: "attention:run:x", kind: "dismiss" })

  const back = await run("restore", "--company", COMPANY, "--item-key", "attention:run:x")
  assert.equal(back.last.ok, true)
  // The key goes in the path, so a colon in it must be escaped, not sent raw.
  assert.ok(seen[1].url.indexOf("attention%3Arun%3Ax") > 0,
            "the item key must be percent-encoded in the path")
})

await group("snooze carries a timestamp in the future", async () => {
  routes["POST /api/companies/" + COMPANY + "/inbox-dismissals"] = { status: 201, body: { ok: true } }

  const hour = await run("snooze", "--company", COMPANY, "--item-key", "attention:a", "--hours", "1")
  assert.equal(hour.last.ok, true)
  assert.equal(seen[0].body.kind, "snooze")
  const soon = new Date(seen[0].body.snoozedUntil).getTime()
  assert.ok(soon > Date.now() + 30 * 60 * 1000, "an hour from now is at least half an hour away")
  assert.ok(soon < Date.now() + 90 * 60 * 1000)

  const tomorrow = await run("snooze", "--company", COMPANY, "--item-key", "attention:a", "--tomorrow")
  assert.equal(tomorrow.last.ok, true)
  const later = new Date(seen[1].body.snoozedUntil)
  assert.ok(later.getTime() > Date.now(), "tomorrow is not in the past")
  assert.equal(later.getMinutes(), 0, "tomorrow morning is on the hour")
})

await group("a retry replays the failed run and changes nothing about it", async () => {
  routes["POST /api/agents/agent-1/wakeup"] = { status: 202, body: { status: "queued" } }

  const result = await run("retry", "--company", COMPANY, "--kind", "run",
                           "--agent", "agent-1", "--run", "run-1")
  assert.equal(result.last.ok, true)
  // The server refuses a retry that tries to override its own context: a fresh
  // session, a different trigger, a debug flag or caller-supplied task markers.
  // So the body is exactly this and nothing else.
  assert.deepEqual(seen[0].body, {
    source: "on_demand",
    triggerDetail: "manual",
    reason: "retry_failed_run",
    failedRunId: "run-1",
    forceFreshSession: false
  })
})

await group("a hand-back resolves the recovery action", async () => {
  routes["POST /api/issues/issue-1/recovery-actions/resolve"] = { status: 200, body: { ok: true } }

  const result = await run("retry", "--company", COMPANY, "--kind", "recovery",
                           "--issue", "issue-1", "--action", "action-1")
  assert.equal(result.last.ok, true)
  assert.deepEqual(seen[0].body, {
    actionId: "action-1", outcome: "restored", sourceIssueStatus: "todo"
  })
})

// ------------------------------------------------------------- the refusals

await group("every refusal comes back in the server's own words", async () => {
  const cases = [
    { status: 409, body: { error: "Only a failed run can be retried." } },
    { status: 409, body: { error: "Resolve the task's blockers before retrying." } },
    { status: 409, body: { error: "Respond to the pending question or confirmation before retrying." } },
    { status: 409, body: { error: "Conversation session changed; this older turn cannot be retried." } },
    {
      status: 409,
      body: {
        error: "The stopped native session requires cleanup and reconciliation before a new attempt.",
        code: "native_session_cleanup_quarantined"
      }
    },
    { status: 403, body: { error: "Board access required" } }
  ]
  for (const answer of cases) {
    routes["POST /api/agents/agent-1/wakeup"] = answer
    const result = await run("retry", "--company", COMPANY, "--kind", "run",
                             "--agent", "agent-1", "--run", "run-1")
    // Exit 0 with a readable answer: the widget must never be left guessing.
    assert.equal(result.code, 0)
    assert.equal(result.last.ok, false)
    assert.equal(result.last.status, answer.status)
    assert.equal(result.last.message, answer.body.error)
    assert.equal(result.last.code, answer.body.code || "")
  }

  // A recovery cause that needs a written evidence note cannot be satisfied
  // from a bar button, and says so in the server's words.
  routes["POST /api/issues/issue-1/recovery-actions/resolve"] = {
    status: 400,
    body: { error: "executionReconciliation.outcomeEvidence must be at least 20 characters" }
  }
  const blocked = await run("retry", "--company", COMPANY, "--kind", "recovery",
                            "--issue", "issue-1", "--action", "action-1")
  assert.equal(blocked.last.ok, false)
  assert.ok(blocked.last.message.indexOf("outcomeEvidence") >= 0)
})

await group("a 202 the server skipped is a refusal, not a queued retry", async () => {
  // Seen on the rig: a run behind a reconciliation blocker answers 202 and
  // starts nothing.
  routes["POST /api/agents/agent-1/wakeup"] = {
    status: 202,
    body: {
      status: "skipped",
      reason: "execution_reconciliation_required",
      message: "Automatic recovery stopped. Recorded work is preserved; actions with unverified outcomes will not be repeated."
    }
  }
  const skipped = await run("retry", "--company", COMPANY, "--kind", "run",
                            "--agent", "agent-1", "--run", "run-1")
  assert.equal(skipped.last.ok, false)
  assert.equal(skipped.last.code, "execution_reconciliation_required")
  assert.ok(skipped.last.message.indexOf("Automatic recovery stopped") === 0)

  // Already running is not stuck: the work is under way.
  routes["POST /api/agents/agent-1/wakeup"] = {
    status: 202,
    body: {
      status: "skipped",
      reason: "issue_execution_deferred",
      message: "Wakeup was deferred because this issue is already being executed by Flaky."
    }
  }
  const deferred = await run("retry", "--company", COMPANY, "--kind", "run",
                             "--agent", "agent-1", "--run", "run-1")
  assert.equal(deferred.last.ok, true)
  assert.equal(deferred.last.code, "issue_execution_deferred")
})

await group("a row missing its ids makes no call at all", async () => {
  const noIds = await run("retry", "--company", COMPANY, "--kind", "run")
  assert.equal(noIds.last.ok, false)
  const noCompany = await run("dismiss", "--item-key", "attention:a")
  assert.equal(noCompany.last.ok, false)
  const noKey = await run("dismiss", "--company", COMPANY)
  assert.equal(noKey.last.ok, false)
  assert.equal(seen.length, 0, "nothing should have reached the instance")
})

await group("an instance that is not answering is a sentence, not a crash", async () => {
  const child = spawn("python3", [script, "dismiss", "--company", COMPANY,
                                  "--item-key", "attention:a",
                                  // Nothing listens here.
                                  "--api-base", "http://127.0.0.1:1", "--timeout", "2"],
                      { stdio: ["ignore", "pipe", "pipe"] })
  let out = ""
  child.stdout.on("data", (chunk) => { out += chunk })
  const code = await new Promise((resolve) => child.on("close", resolve))
  const result = JSON.parse(out.trim().split("\n").pop())
  assert.equal(code, 0)
  assert.equal(result.ok, false)
  assert.ok(result.message.length > 0)
})

// ------------------------------------------------------------ the skip report

const SINCE = "2026-11-08T10:00:00Z"

function reportSkip(stateHome, stdinText, ...args) {
  return new Promise((resolve, reject) => {
    const child = spawn("python3", [script, "report-skip", ...args, "--api-base", base, "--timeout", "5"],
                        { stdio: ["pipe", "pipe", "pipe"],
                          env: { ...process.env, XDG_STATE_HOME: stateHome } })
    let out = ""
    let err = ""
    child.stdout.on("data", (chunk) => { out += chunk })
    child.stderr.on("data", (chunk) => { err += chunk })
    child.on("error", reject)
    child.on("close", (code) => {
      try {
        const lines = out.split("\n").filter((line) => line.trim() !== "")
        resolve({ code: code, last: JSON.parse(lines[lines.length - 1]), stderr: err })
      } catch {
        reject(new Error("unparseable output: " + out + err))
      }
    })
    child.stdin.end(stdinText)
  })
}

function skipStateHome(target) {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "paperclip-state-"))
  if (target) {
    const dir = path.join(home, "omarchy", "paperclipai")
    fs.mkdirSync(dir, { recursive: true })
    fs.writeFileSync(path.join(dir, "skip-report.json"), JSON.stringify(target))
  }
  return home
}

const ISSUES = "POST /api/companies/" + COMPANY + "/issues"

await group("a skip with no owner set on this machine files nothing", async () => {
  routes[ISSUES] = { status: 201, body: { id: "issue-1" } }
  const home = skipStateHome(null)
  const result = await reportSkip(home, "on 'detached HEAD', not develop",
                                  "--plugin", "sceny.devices", "--since", SINCE)
  assert.equal(result.last.ok, false)
  assert.equal(seen.length, 0)
  fs.rmSync(home, { recursive: true, force: true })
})

await group("a skip files one task for the plugin line, with the plugin, the start and the reason", async () => {
  routes[ISSUES] = { status: 201, body: { id: "issue-1", identifier: "SCE-1" } }
  const home = skipStateHome({ companyId: COMPANY, assigneeAgentId: "agent-omar" })
  const result = await reportSkip(home, "on 'detached HEAD', not develop\n",
                                  "--plugin", "sceny.devices", "--since", SINCE)
  assert.equal(result.last.ok, true)
  assert.equal(seen.length, 1)
  const body = seen[0].body
  assert.equal(body.assigneeAgentId, "agent-omar")
  assert.equal(body.status, "todo")
  assert.ok(body.title.indexOf("sceny.devices") >= 0)
  assert.ok(body.description.indexOf(SINCE) >= 0)
  assert.ok(body.description.indexOf("Reason: on 'detached HEAD', not develop") >= 0)
  fs.rmSync(home, { recursive: true, force: true })
})

await group("a skip with a malformed plugin id or start time is refused before any call", async () => {
  routes[ISSUES] = { status: 201, body: { id: "issue-1" } }
  const home = skipStateHome({ companyId: COMPANY, assigneeAgentId: "agent-omar" })
  const bad = [
    ["--plugin", "Bad Plugin", "--since", SINCE],
    ["--plugin", "sceny.devices", "--since", "yesterday"],
  ]
  for (const args of bad) {
    const result = await reportSkip(home, "reason", ...args)
    assert.equal(result.last.ok, false)
  }
  assert.equal(seen.length, 0)
  fs.rmSync(home, { recursive: true, force: true })
})

await group("a refused skip report says so, with the server's words", async () => {
  routes[ISSUES] = { status: 403, body: { error: "Board access required" } }
  const home = skipStateHome({ companyId: COMPANY, assigneeAgentId: "agent-omar" })
  const result = await reportSkip(home, "reason", "--plugin", "sceny.devices", "--since", SINCE)
  assert.equal(result.last.ok, false)
  assert.equal(result.last.status, 403)
  assert.ok(result.last.message.indexOf("Board access required") >= 0)
  fs.rmSync(home, { recursive: true, force: true })
})

// --------------------------------------------------------------- the batch

await group("retry all is capped, sequential, and counts both halves", async () => {
  const items = [1, 2, 3, 4, 5, 6, 7].map(failedRunItem)
  items.splice(2, 0, { sourceKind: "review", subject: { kind: "issue", id: "i" } })
  routes["GET /api/companies/" + COMPANY + "/attention"] = attentionFeed(items)
  // Two of the five refuse.
  for (const n of [1, 2, 4]) {
    routes["POST /api/agents/agent-" + n + "/wakeup"] = { status: 202, body: { status: "queued" } }
  }
  for (const n of [3, 5]) {
    routes["POST /api/agents/agent-" + n + "/wakeup"] =
      { status: 409, body: { error: "Only a failed run can be retried." } }
  }

  const result = await run("retry-all", "--company", COMPANY, "--limit", "5")
  assert.equal(result.last.action, "retry-all")
  assert.equal(result.last.attempted, 5, "the cap is the cap")
  assert.equal(result.last.retried, 3)
  assert.equal(result.last.refused, 2)
  assert.equal(result.last.message, "retried 3 · refused 2")
  // The review row in the middle of the feed is never touched: it is waiting
  // on a person, and there a retry would approve something nobody read.
  assert.equal(seen.filter((r) => r.method === "POST").length, 5)
  // One at a time. 124 concurrent agent runs is a self-inflicted outage.
  const progress = result.lines.filter((line) => line.progress)
  assert.equal(progress.length, 5, "one progress line per row")
  assert.deepEqual(progress.map((line) => line.progress.done), [0, 1, 2, 3, 4])
  assert.equal(progress[0].progress.total, 5)
  // A refusal keeps the server's words, per row.
  const refusals = result.last.results.filter((r) => !r.ok)
  assert.equal(refusals.length, 2)
  assert.equal(refusals[0].message, "Only a failed run can be retried.")
})

await group("retry all over an empty list says so and calls nothing", async () => {
  routes["GET /api/companies/" + COMPANY + "/attention"] = attentionFeed([
    { sourceKind: "review", subject: { kind: "issue", id: "i" } }
  ])
  const result = await run("retry-all", "--company", COMPANY)
  assert.equal(result.last.ok, true)
  assert.equal(result.last.attempted, 0)
  assert.equal(result.last.message, "Nothing to try again")
  assert.equal(seen.filter((r) => r.method === "POST").length, 0)
})

await group("retry all follows the filter it was given", async () => {
  routes["GET /api/companies/" + COMPANY + "/attention"] = attentionFeed([failedRunItem(1)])
  routes["POST /api/agents/agent-1/wakeup"] = { status: 202, body: { status: "queued" } }
  await run("retry-all", "--company", COMPANY, "--filter", "all")
  assert.ok(seen[0].url.indexOf("includeDismissed=true") > 0,
            "the All filter has to read the same list the panel shows")
  assert.ok(seen[0].url.indexOf("sort=decide") > 0, "and in the same order")
})

await group("retry all under All leaves a snoozed failure alone", async () => {
  const snoozed = failedRunItem(2)
  snoozed.dismissal = { kind: "snooze", snoozedUntil: new Date(Date.now() + 3600000).toISOString(), isActive: true }
  routes["GET /api/companies/" + COMPANY + "/attention"] = attentionFeed([failedRunItem(1), snoozed])
  routes["POST /api/agents/agent-1/wakeup"] = { status: 202, body: { status: "queued" } }
  routes["POST /api/agents/agent-2/wakeup"] = { status: 202, body: { status: "queued" } }
  const result = await run("retry-all", "--company", COMPANY, "--filter", "all")
  assert.equal(result.last.attempted, 1, "the panel does not list it, so it is not repeated")
  assert.deepEqual(seen.filter((r) => r.method === "POST").map((r) => r.url), ["/api/agents/agent-1/wakeup"])
})

// ------------------------------------------------------------ the backlog

await group("clear-failed counts before it clears, and only clears failures", async () => {
  const old = new Date(Date.now() - 30 * 86400000).toISOString()
  const fresh = new Date().toISOString()
  routes["GET /api/companies/" + COMPANY + "/attention"] = attentionFeed([
    { sourceKind: "failed_run", subject: { kind: "run", id: "r1" },
      dismissalKey: "attention:run:r1", activityAt: old },
    { sourceKind: "failed_run", subject: { kind: "run", id: "r2" },
      dismissalKey: "attention:run:r2", activityAt: old },
    { sourceKind: "failed_run", subject: { kind: "run", id: "r3" },
      dismissalKey: "attention:run:r3", activityAt: fresh },
    { sourceKind: "blocker_attention", subject: { kind: "issue", id: "i1" },
      dismissalKey: "attention:blocker:i1", activityAt: old }
  ])
  routes["POST /api/companies/" + COMPANY + "/inbox-dismissals"] = { status: 201, body: { ok: true } }

  const counted = await run("clear-failed", "--company", COMPANY, "--older-than-days", "7")
  assert.equal(counted.last.matched, 2, "two old failures, and nothing else")
  assert.equal(counted.last.cleared, 0, "counting must not clear anything")
  assert.equal(seen.filter((r) => r.method === "POST").length, 0)

  seen = []
  const applied = await run("clear-failed", "--company", COMPANY,
                            "--older-than-days", "7", "--apply")
  assert.equal(applied.last.cleared, 2)
  const posted = seen.filter((r) => r.method === "POST").map((r) => r.body.itemKey)
  assert.deepEqual(posted, ["attention:run:r1", "attention:run:r2"])
})

// ------------------------------------------------------- the reading half
//
// The probe is what hands the write path its ids, and what the bubble counts.
// Both halves are pinned against the same stub so they cannot drift apart.

const probe = path.join(root, "bin", "omarchy-paperclip-status")

// A machine with no Paperclip (CI) reads "not set up" before it reads the
// inbox, so the probe gets a data dir that holds an instance.
const dataDir = fs.mkdtempSync(path.join(os.tmpdir(), "paperclip-data-"))
fs.mkdirSync(path.join(dataDir, "instances", "default"), { recursive: true })

function runProbe(...args) {
  return runProbeAt(base, ...args)
}

function runProbeAt(apiBase, ...args) {
  return new Promise((resolve, reject) => {
    const child = spawn("python3", [probe, "--compact", ...args, "--api-base", apiBase],
                        { stdio: ["ignore", "pipe", "pipe"],
                          env: { ...process.env, PAPERCLIP_DATA_DIR: dataDir,
                                 XDG_STATE_HOME: path.join(dataDir, "state") } })
    let out = ""
    child.stdout.on("data", (chunk) => { out += chunk })
    child.on("error", reject)
    child.on("close", () => {
      try {
        resolve(JSON.parse(out))
      } catch (error) {
        reject(new Error("unparseable probe output: " + out))
      }
    })
  })
}

await group("the probe counts the whole inbox, never the desk badge", async () => {
  routes["GET /api/health"] = { status: 200, body: { status: "ok", version: "test" } }
  routes["GET /api/companies"] = {
    status: 200,
    body: { companies: [{ id: COMPANY, name: "Sceny", issuePrefix: "SCE" }] }
  }
  routes["GET /api/companies/" + COMPANY + "/heartbeat-runs"] = { status: 200, body: { runs: [] } }
  routes["GET /api/companies/" + COMPANY + "/attention"] = {
    status: 200,
    body: {
      totalCount: 147,
      // The number that could never be cleared. Nothing may read it.
      deskBadgeCount: 9,
      countsBySourceKind: { failed_run: 124, review: 3, blocker_attention: 20 },
      items: [failedRunItem(1), {
        sourceKind: "review",
        subject: { kind: "issue", id: "iss-1", identifier: "SCE-39", title: "Accept the gate" },
        dismissalKey: "attention:review:iss-1",
        whyNow: "Issue is in review without a maintained reviewer."
      }]
    }
  }

  const report = await runProbe("--inbox-items", "10")
  assert.equal(report.attention, 147, "the count is the whole feed")
  assert.equal(report.inboxTotal, 147)
  assert.equal(report.inboxShown, 2, "and it says how many of them it listed")
  assert.equal(report.retryableCount, 124, "the Retry all counter is the failed-run count")
  assert.equal(report.summary, "147 need you")
  // The server already ranked the feed in decide order. A second sort on the
  // client is how the list stopped matching the number.
  assert.ok(seen.some((r) => r.url.indexOf("sort=decide") > 0))
  assert.equal(report.needs[0].kind, "failed_run")

  // Every id the write path needs survives the projection.
  const failed = report.needs[0]
  assert.equal(failed.itemKey, "attention:run:run-1")
  assert.equal(failed.agentId, "agent-1")
  assert.equal(failed.runId, "run-1")
  assert.equal(failed.companyId, COMPANY)
  assert.equal(failed.retryable, true)
  assert.equal(failed.retryKind, "run")
  assert.equal(failed.isError, true)

  // A review is waiting on a person: no attempt to repeat, so no button.
  const review = report.needs[1]
  assert.equal(review.retryable, false)
  assert.equal(review.retryKind, "")
  assert.equal(review.isError, false)
  assert.equal(review.identifier, "SCE-39")
  assert.equal(review.itemKey, "attention:review:iss-1")
})

// The shape the real server sends (seen on the rig): the snooze lives inside
// the dismissal, and the top-level snoozedUntil is null.
function snoozedReview(id, title) {
  return {
    sourceKind: "review",
    subject: { kind: "issue", id: id, identifier: "SCE-1", title: title },
    dismissalKey: "attention:review:" + id,
    snoozedUntil: null,
    dismissal: { kind: "snooze", snoozedUntil: new Date(Date.now() + 3600000).toISOString(), isActive: true }
  }
}

function clearedReview(id, title) {
  return {
    sourceKind: "review",
    subject: { kind: "issue", id: id, identifier: "SCE-2", title: title },
    dismissalKey: "attention:review:" + id,
    dismissal: { kind: "dismiss", dismissedAt: new Date().toISOString(), isActive: true }
  }
}

function openReview(id, title) {
  return {
    sourceKind: "review",
    subject: { kind: "issue", id: id, identifier: "SCE-3", title: title },
    dismissalKey: "attention:review:" + id
  }
}

await group("a row snoozed in Paperclip is not listed or counted, under either filter", async () => {
  routes["GET /api/health"] = { status: 200, body: { status: "ok" } }
  routes["GET /api/companies"] = {
    status: 200, body: { companies: [{ id: COMPANY, name: "Sceny" }] }
  }
  routes["GET /api/companies/" + COMPANY + "/heartbeat-runs"] = { status: 200, body: { runs: [] } }
  // The server's two answers: the open inbox, and the feed with what you hid.
  routes["GET /api/companies/" + COMPANY + "/attention"] = (request) =>
    request.url.indexOf("includeDismissed=true") > 0
      ? { status: 200, body: { totalCount: 3, countsBySourceKind: { review: 3 },
                               items: [snoozedReview("iss-2", "Snoozed one"),
                                       openReview("iss-3", "Open one"),
                                       clearedReview("iss-4", "Cleared one")] } }
      : { status: 200, body: { totalCount: 1, countsBySourceKind: { review: 1 },
                               items: [openReview("iss-3", "Open one")] } }

  const needsMe = await runProbe()
  assert.ok(seen.every((r) => r.url.indexOf("includeDismissed") < 0), "the open inbox asks for the open inbox")
  // One attention query per company: the closed bar asks for this filter
  // under either setting (Model.probeInboxFilter).
  assert.equal(seen.filter((r) => r.url.indexOf("/attention") > 0).length, 1)
  assert.equal(needsMe.inboxFilter, "needs-me")
  assert.deepEqual(needsMe.needs.map((r) => r.title), ["Open one"])

  seen = []
  const all = await runProbe("--inbox-filter", "all")
  assert.equal(all.inboxFilter, "all")
  assert.ok(seen.some((r) => r.url.indexOf("includeDismissed=true") > 0))
  // What you cleared is listed, so clearing one by mistake is findable; what
  // you snoozed is not listed at all.
  assert.deepEqual(all.needs.map((r) => r.title), ["Open one", "Cleared one"])
  assert.equal(all.needs[0].hidden, false)
  assert.equal(all.needs[1].hidden, true)
  assert.equal(all.needs[1].snoozedUntil, "")
  // The count is the open inbox under either filter: nothing hidden needs you.
  assert.equal(all.attention, 1)
  assert.equal(all.inboxTotal, 1)
  assert.deepEqual(all.inboxCounts, { review: 1 })
  assert.equal(all.summary, needsMe.summary)
})

await group("a snooze or a clear that is spent hides nothing", async () => {
  routes["GET /api/health"] = { status: 200, body: { status: "ok" } }
  routes["GET /api/companies"] = {
    status: 200, body: { companies: [{ id: COMPANY, name: "Sceny" }] }
  }
  routes["GET /api/companies/" + COMPANY + "/heartbeat-runs"] = { status: 200, body: { runs: [] } }
  const past = new Date(Date.now() - 3600000).toISOString()
  // The server attaches the dismissal even when it is spent, and says so.
  const woke = openReview("iss-5", "Snooze ran out")
  woke.dismissal = { kind: "snooze", snoozedUntil: past, isActive: false }
  const moved = openReview("iss-6", "Moved after it was cleared")
  moved.dismissal = { kind: "dismiss", dismissedAt: past, isActive: false }
  // An older server that does not say: the time decides.
  const older = openReview("iss-7", "Older server")
  older.dismissal = { kind: "snooze", snoozedUntil: past }
  const own = openReview("iss-8", "Own snooze ran out")
  own.snoozedUntil = past
  routes["GET /api/companies/" + COMPANY + "/attention"] = attentionFeed([woke, moved, older, own])

  const report = await runProbe()
  assert.equal(report.needs.length, 4)
  for (const row of report.needs) {
    assert.equal(row.hidden, false, row.title + " is open again")
    assert.equal(row.snoozedUntil, "", row.title + " is not snoozed")
  }
})

await group("an inbox the probe could not read says so, instead of reading zero", async () => {
  routes["GET /api/health"] = { status: 200, body: { status: "ok" } }
  routes["GET /api/companies"] = {
    status: 200, body: { companies: [{ id: COMPANY, name: "Sceny" }] }
  }
  routes["GET /api/companies/" + COMPANY + "/heartbeat-runs"] = { status: 200, body: { runs: [] } }
  // The attention call fails while the instance is otherwise fine. Reading
  // that as "nothing is waiting" is how a number nobody can trust is born.
  routes["GET /api/companies/" + COMPANY + "/attention"] = { status: 500, body: { error: "boom" } }

  const report = await runProbe()
  assert.equal(report.inboxStale, true)
  assert.equal(report.attention, 0)
  assert.ok(report.problems.some((p) => p.indexOf("Sceny") >= 0 && p.indexOf("incomplete") >= 0),
            "the panel has to be able to say why the count is short")
})

await group("a list the probe could not fetch is flagged, not read as empty", async () => {
  routes["GET /api/health"] = { status: 200, body: { status: "ok" } }
  routes["GET /api/companies"] = { status: 500, body: { error: "boom" } }
  let report = await runProbe()
  assert.equal(report.reachable, true)
  assert.equal(report.inboxStale, true)
  assert.equal(report.runsStale, true)
  assert.ok(report.problems.some((p) => p.indexOf("companies") >= 0 && p.indexOf("incomplete") >= 0))

  routes["GET /api/companies"] = {
    status: 200, body: { companies: [{ id: COMPANY, name: "Sceny" }] }
  }
  routes["GET /api/companies/" + COMPANY + "/attention"] = {
    status: 200, body: { totalCount: 0, countsBySourceKind: {}, items: [] }
  }
  routes["GET /api/companies/" + COMPANY + "/heartbeat-runs"] = { status: 500, body: { error: "boom" } }
  report = await runProbe()
  assert.equal(report.runsStale, true)
  assert.equal(report.inboxStale, false)
  assert.equal(report.working, 0)

  routes["GET /api/companies/" + COMPANY + "/heartbeat-runs"] = { status: 200, body: { runs: [] } }
  report = await runProbe()
  assert.equal(report.runsStale, false, "an empty run list that was read is not stale")
  const redacted = await runProbe("--redacted")
  assert.equal(redacted.runsStale, false)
})

// An id goes into a request path only in the server's own shape. One with a
// `/`, `?`, `#` or `..` would send the token's request elsewhere on the instance.
const BAD_IDS = ["a/b", "../wakeup", "..", "a.b", "x:y", "a?b=1", "a#b", "a%2Fb", "a b", "a\nb", "x".repeat(81)]

await group("an id that is not an id never reaches a request path", async () => {
  for (const bad of BAD_IDS) {
    seen = []
    const calls = [
      ["dismiss", "--company", bad, "--item-key", "attention:run:x"],
      ["restore", "--company", bad, "--item-key", "attention:run:x"],
      ["snooze", "--company", bad, "--item-key", "attention:run:x", "--hours", "1"],
      ["retry-all", "--company", bad],
      ["clear-failed", "--company", bad],
      ["retry", "--company", COMPANY, "--kind", "run", "--agent", bad, "--run", "run-1"],
      ["retry", "--company", COMPANY, "--kind", "recovery", "--issue", bad, "--action", "act-1"],
    ]
    for (const args of calls) {
      const result = await run(...args)
      assert.equal(result.code, 0, args.join(" "))
      assert.equal(result.last.ok, false, JSON.stringify(args))
    }
    assert.deepEqual(seen, [], "no request for " + JSON.stringify(bad))
  }

  // A batch skips a row whose agent id from the feed is not one, and still
  // repeats the others.
  seen = []
  const odd = failedRunItem(2)
  odd.subject.metadata.agentId = "../agents/x"
  routes["GET /api/companies/" + COMPANY + "/attention"] = attentionFeed([failedRunItem(1), odd])
  routes["POST /api/agents/agent-1/wakeup"] = { status: 202, body: { id: "run-new" } }
  const batch = await run("retry-all", "--company", COMPANY)
  assert.equal(batch.last.retried, 1)
  assert.equal(batch.last.refused, 1)
  assert.deepEqual(seen.filter((r) => r.method === "POST").map((r) => r.url), ["/api/agents/agent-1/wakeup"])

  // The probe asks nothing about a company whose id is not one.
  seen = []
  routes = {}
  routes["GET /api/health"] = { status: 200, body: { status: "ok", version: "test" } }
  routes["GET /api/companies"] = {
    status: 200, body: { companies: BAD_IDS.map((id) => ({ id: id, name: "Odd" })) }
  }
  const report = await runProbe()
  assert.deepEqual(report.companies, [])
  assert.deepEqual(seen.map((r) => r.url), ["/api/health", "/api/companies"])
})

await group("an instance that is down is still a readable report", async () => {
  routes = {}
  const report = await runProbe()
  assert.equal(report.state, "stopped")
  assert.equal(report.attention, 0)
  assert.equal(report.retryableCount, 0)
  assert.deepEqual(report.needs, [])
  assert.equal(report.stoppedByUser, false)
})

await group("the owner's stop is a state, and running through it is a fault", async () => {
  const stateDir = path.join(dataDir, "state", "omarchy", "paperclipai")
  const marker = path.join(stateDir, "stopped-by-user")
  fs.mkdirSync(stateDir, { recursive: true })
  fs.writeFileSync(marker, "\n")
  try {
    routes = {}
    let report = await runProbe()
    assert.equal(report.state, "off", "down while stopped on purpose is not a fault")
    assert.equal(report.stoppedByUser, true)
    assert.equal(report.attention, 0)

    // Nothing listening is what the stop asked for: no problem line under it.
    const closed = http.createServer()
    await new Promise((resolve) => closed.listen(0, "127.0.0.1", resolve))
    const closedBase = "http://127.0.0.1:" + closed.address().port
    await new Promise((resolve) => closed.close(resolve))
    report = await runProbeAt(closedBase)
    assert.equal(report.state, "off")
    assert.deepEqual(report.problems, [], "a stop on purpose lists no problem")
    fs.rmSync(marker, { force: true })
    report = await runProbeAt(closedBase)
    assert.equal(report.state, "stopped")
    assert.equal(report.problems.length, 1, "down without a stop still says why")
    fs.writeFileSync(marker, "\n")

    routes["GET /api/health"] = { status: 200, body: { status: "ok", version: "test" } }
    routes["GET /api/companies"] = { status: 200, body: { companies: [] } }
    report = await runProbe()
    assert.equal(report.state, "idle", "a stop that has just been asked for is still landing")

    const old = new Date(Date.now() - 10 * 60 * 1000)
    fs.utimesSync(marker, old, old)
    report = await runProbe()
    assert.equal(report.state, "running-unwanted")
    assert.equal(report.stoppedByUser, true)
    assert.equal((await runProbe("--redacted")).stoppedByUser, true)
  } finally {
    fs.rmSync(marker, { force: true })
    routes = {}
  }
})

server.close()
fs.rmSync(dataDir, { recursive: true, force: true })
console.log("all groups passed")
