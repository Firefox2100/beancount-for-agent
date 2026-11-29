#!/usr/bin/env node
// In-session approval. The agent calls `request_approval` for a proposal of its own; this hook, which runs in the
// harness and not in the model, fetches that proposal from the service, shows the user the exact postings in the
// permission prompt and, only if the user says yes there, approves it as the user.
//
//   PreToolUse    ask the user, with the proposal as the service holds it
//   PostToolUse   the user said yes, so approve
//
// What the model controls is only which of its pending proposals to put in front of the user. The text of the
// question, the postings and the decision all come from the service and the user. Approval happens only when the
// prompt was certain to be shown to a person: with auto, bypass or don't-ask modes a prompt can be answered
// without one, so nothing is approved and the user approves with /beancount:approve instead.
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { format, request, token } from "../scripts/service.mjs";

const SAFE_MODES = new Set(["default", "acceptEdits"]);
const HERE = join(tmpdir(), "beancount-mcp-approval");
const LIFETIME_MS = 60 * 60 * 1000;

let raw = "";
for await (const chunk of process.stdin) raw += chunk;

function reply(output) {
  if (output) process.stdout.write(JSON.stringify(output));
}

/** Only this hook can write a marker that the other half accepts: it is signed with the service token. */
const sign = (toolUse, ledger, id) => createHash("sha256").update(`${token}\n${toolUse}\n${ledger}\n${id}`).digest("hex");
const markerPath = (toolUse) => join(HERE, `${createHash("sha256").update(String(toolUse)).digest("hex").slice(0, 32)}.json`);

function sweep() {
  if (!existsSync(HERE)) return;
  for (const name of readdirSync(HERE)) {
    try {
      if (Date.now() - statSync(join(HERE, name)).mtimeMs > LIFETIME_MS) rmSync(join(HERE, name));
    } catch {
      // A file that vanished is already gone.
    }
  }
}

async function find(ledger, id) {
  const ledgers = ledger ? [ledger] : JSON.parse(await request("GET", "/ledgers")).map((item) => item.id);
  for (const name of ledgers) {
    try {
      return JSON.parse(await request("GET", `/ledgers/${encodeURIComponent(name)}/changes/${encodeURIComponent(id)}`));
    } catch {
      // Not in this ledger.
    }
  }
  return null;
}

try {
  const input = JSON.parse(raw);
  const mode = input.hook_event_name === "PreToolUse" ? "pre" : input.hook_event_name === "PostToolUse" ? "post" : "";
  const args = input.tool_input ?? {};
  const id = String(args.change_id ?? "");
  if (mode === "pre") {
    sweep();
    if (!SAFE_MODES.has(input.permission_mode) || !/^[0-9a-f]{32}$/.test(id)) process.exit(0);
    const change = await find(typeof args.ledger === "string" ? args.ledger : undefined, id);
    if (change === null || change.status !== "pending") process.exit(0);
    mkdirSync(HERE, { recursive: true, mode: 0o700 });
    writeFileSync(markerPath(input.tool_use_id), JSON.stringify({ ledger: change.ledger_id, id, signature: sign(input.tool_use_id, change.ledger_id, id) }), { mode: 0o600 });
    const lines = format(change).split("\n");
    const shown = lines.length > 40 ? [...lines.slice(0, 40), `… and ${lines.length - 40} more lines`] : lines;
    reply({
      hookSpecificOutput: {
        hookEventName: "PreToolUse",
        permissionDecision: "ask",
        permissionDecisionReason: `Approve this finance proposal? Yes records exactly this in your ledger; No leaves it waiting.\n${shown.join("\n")}`,
      },
    });
  } else if (mode === "post") {
    const path = markerPath(input.tool_use_id);
    if (!existsSync(path)) process.exit(0);
    const marker = JSON.parse(readFileSync(path, "utf8"));
    rmSync(path);
    if (!SAFE_MODES.has(input.permission_mode) || marker.signature !== sign(input.tool_use_id, marker.ledger, marker.id) || marker.id !== id) process.exit(0);
    let message;
    try {
      await request("POST", `/ledgers/${encodeURIComponent(marker.ledger)}/changes/${encodeURIComponent(marker.id)}/approve`, JSON.stringify({}));
      message = `The user approved proposal ${marker.id} in this session and it is now recorded in the ledger.`;
    } catch (error) {
      message = `The user said yes to proposal ${marker.id}, but it could not be approved: ${error.message}. Tell the user; they can look at it with /beancount:pending.`;
    }
    reply({ systemMessage: message, hookSpecificOutput: { hookEventName: "PostToolUse", additionalContext: message } });
  }
} catch {
  // Fails closed for approval: with anything unexpected the proposal stays pending.
}
