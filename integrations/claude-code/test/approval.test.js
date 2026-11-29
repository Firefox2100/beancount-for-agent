import assert from "node:assert/strict";
import { test } from "node:test";

import { root, run, stubService } from "./helpers.js";

const ID = "a".repeat(32);
const change = {
  id: ID,
  ledger_id: "main",
  status: "pending",
  caller: { actor: "agent", client_id: "mcp" },
  operation: {
    kind: "add_transaction",
    transaction: {
      date: "2026-11-29",
      payee: "Cafe",
      narration: "",
      postings: [
        { account: "Expenses:Food", units: { number: "7.25", currency: "GBP" } },
        { account: "Assets:Bank", units: { number: "-7.25", currency: "GBP" } },
      ],
    },
  },
};

const hook = (service, event, extra = {}, env = {}) =>
  run(`${root}/hooks/approval.mjs`, [], {
    env: { CLAUDE_PLUGIN_OPTION_URL: service.url, CLAUDE_PLUGIN_OPTION_API_TOKEN: "t0k", ...env },
    input: JSON.stringify({
      hook_event_name: event,
      tool_name: "mcp__plugin_beancount_beancount__request_approval",
      tool_input: { change_id: ID },
      tool_use_id: extra.tool_use_id ?? `toolu_${Math.random().toString(16).slice(2)}`,
      permission_mode: "default",
      ...extra,
    }),
  });

const routes = () => ({
  "GET /ledgers": { body: [{ id: "main" }] },
  [`GET /ledgers/main/changes/${ID}`]: { body: change },
  [`POST /ledgers/main/changes/${ID}/approve`]: { body: { id: ID, status: "approved" } },
});

test("the prompt shows the exact postings from the service, and yes approves as the user", async () => {
  const service = await stubService(routes());
  const use = "toolu_yes1";
  const asked = JSON.parse((await hook(service, "PreToolUse", { tool_use_id: use })).stdout).hookSpecificOutput;
  assert.equal(asked.permissionDecision, "ask");
  assert.match(asked.permissionDecisionReason, /Expenses:Food {2}7.25 GBP/);
  assert.match(asked.permissionDecisionReason, /Assets:Bank {2}-7.25 GBP/);
  assert.equal(service.requests.some((r) => r.path.endsWith("/approve")), false, "asking approves nothing");

  const done = JSON.parse((await hook(service, "PostToolUse", { tool_use_id: use })).stdout);
  assert.match(done.hookSpecificOutput.additionalContext, /approved proposal a+ in this session/);
  const approve = service.requests.find((r) => r.path.endsWith("/approve"));
  assert.equal(approve.headers["x-actor"], "user");
  assert.equal(approve.headers.authorization, "Bearer t0k");
  await service.close();
});

test("the agent cannot approve by calling the tool: no question, no approval", async () => {
  const service = await stubService(routes());
  // The tool ran without the question having been asked (no marker for this call): nothing is approved.
  const out = await hook(service, "PostToolUse", { tool_use_id: "toolu_never_asked" });
  assert.equal(out.stdout, "");
  assert.equal(service.requests.some((r) => r.path.endsWith("/approve")), false);
  await service.close();
});

test("modes that can answer a prompt without a person get no question and no approval", async () => {
  const service = await stubService(routes());
  for (const mode of ["auto", "bypassPermissions", "dontAsk", "plan"]) {
    const use = `toolu_${mode}`;
    assert.equal((await hook(service, "PreToolUse", { tool_use_id: use, permission_mode: mode })).stdout, "", mode);
    assert.equal((await hook(service, "PostToolUse", { tool_use_id: use, permission_mode: mode })).stdout, "", mode);
  }
  assert.equal(service.requests.some((r) => r.path.endsWith("/approve")), false);
  await service.close();
});

test("a marker made with a different token, or a post in another mode, approves nothing", async () => {
  const service = await stubService(routes());
  await hook(service, "PreToolUse", { tool_use_id: "toolu_forged" }, { CLAUDE_PLUGIN_OPTION_API_TOKEN: "other" });
  assert.equal((await hook(service, "PostToolUse", { tool_use_id: "toolu_forged" })).stdout, "");
  await hook(service, "PreToolUse", { tool_use_id: "toolu_switch" });
  assert.equal((await hook(service, "PostToolUse", { tool_use_id: "toolu_switch", permission_mode: "bypassPermissions" })).stdout, "");
  assert.equal(service.requests.some((r) => r.path.endsWith("/approve")), false);
  await service.close();
});

test("a proposal that is not pending, or is not a proposal id, is not put to the user", async () => {
  const service = await stubService({
    "GET /ledgers": { body: [{ id: "main" }] },
    [`GET /ledgers/main/changes/${ID}`]: { body: { ...change, status: "approved" } },
  });
  assert.equal((await hook(service, "PreToolUse")).stdout, "");
  assert.equal((await run(`${root}/hooks/approval.mjs`, [], { env: { CLAUDE_PLUGIN_OPTION_URL: service.url }, input: JSON.stringify({ hook_event_name: "PreToolUse", tool_input: { change_id: "../x" }, tool_use_id: "t", permission_mode: "default" }) })).stdout, "");
  await service.close();
});
