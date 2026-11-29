#!/usr/bin/env node
// Review and resolve what the agent proposed, through the REST API. For the user, never the agent:
// only the slash commands call it. Needs Node 18 or newer and nothing else — no curl, no jq — so it
// runs the same on macOS, Linux and Windows.
//
//   review pending [LEDGER]        proposals waiting for approval, across ledgers
//   review show LEDGER ID          one proposal with its postings
//   review approve LEDGER ID       commit it
//   review reject LEDGER ID [NOTE] refuse it
//   review due [LEDGER]            what is due soon
//   review details LEDGER ACCOUNT [FIELD=VALUE ...] [-FIELD ...]
//                                  show an account's bank details in full, set fields, or
//                                  clear them with a leading dash. Run it in your own terminal:
//                                  anything typed into the chat is seen by the agent.
//
// Settings come from the environment or the token file, never from arguments:
//   BEANCOUNT_MCP_URL (default http://127.0.0.1:8000)
//   BEANCOUNT_MCP_AUTH_TOKEN, else the plugin's stored token (CLAUDE_PLUGIN_OPTION_API_TOKEN),
//   else the first line of BEANCOUNT_MCP_TOKEN_FILE
//   (default ~/.config/beancount-mcp/token)
import { readFileSync } from "node:fs";
import { basename } from "node:path";
import { format, request, requestForm, url } from "./service.mjs";

const USAGE = `review pending [LEDGER]        proposals waiting for approval, across ledgers
review show LEDGER ID          one proposal with its postings
review approve LEDGER ID       commit it
review reject LEDGER ID [NOTE] refuse it
review due [LEDGER]            what is due soon
review receipt LEDGER FILE [TRANSACTION]
                               store a receipt file from this computer, optionally linking it
review unreceipt LEDGER PATH   remove a stored receipt no entry links to (kept in the trash folder)
review tools                   the groups of tools on offer and how to change them
review details LEDGER ACCOUNT [FIELD=VALUE ...] [-FIELD ...]
                               show an account's bank details in full, set fields, or clear
                               them with a leading dash`;

const out = (text) => process.stdout.write(text.endsWith("\n") ? text : `${text}\n`);
const fail = (text) => {
  process.stderr.write(`${text}\n`);
  process.exit(1);
};

/** api METHOD PATH [JSON]: print the body, fail with the service's reason. */
async function api(method, path, body) {
  try {
    return await request(method, path, body);
  } catch (error) {
    return fail(error.message);
  }
}

/** Ledgers to act on: the one named, or everyone the service knows. */
async function ledgerIds(argument) {
  if (argument !== undefined && argument !== "") return argument.split(/\s+/).filter((id) => id !== "");
  const ledgers = JSON.parse(await api("GET", "/ledgers"));
  return (Array.isArray(ledgers) ? ledgers : []).map((ledger) => ledger.id).filter((id) => typeof id === "string");
}

const owed = (amounts) =>
  Object.entries(amounts ?? {})
    .map(([currency, value]) => `${value} ${currency}`)
    .join(", ");

const [command, ...args] = process.argv.slice(2);

switch (command) {
  case "pending": {
    const ids = await ledgerIds(args[0]);
    let found = false;
    for (const ledger of ids) {
      const list = JSON.parse(await api("GET", `/ledgers/${ledger}/changes?status=pending`));
      const proposals = (Array.isArray(list) ? list : []).sort((left, right) =>
        String(left.created_at ?? "").localeCompare(String(right.created_at ?? "")),
      );
      if (proposals.length === 0) continue;
      found = true;
      for (const change of proposals) process.stdout.write(`${format(change)}\n\n`);
    }
    if (!found) out("nothing pending");
    break;
  }
  case "show": {
    if (args.length < 2) fail("usage: review show LEDGER ID");
    out(format(JSON.parse(await api("GET", `/ledgers/${args[0]}/changes/${args[1]}`))));
    break;
  }
  case "approve":
  case "reject": {
    if (args.length < 2) fail(`usage: review ${command} LEDGER ID [NOTE]`);
    const note = args.slice(2).join(" ");
    const result = JSON.parse(await api("POST", `/ledgers/${args[0]}/changes/${args[1]}/${command}`, JSON.stringify({ note: note === "" ? null : note })));
    out(`${args[1]}: ${result.status}`);
    break;
  }
  case "due": {
    const ids = await ledgerIds(args[0]);
    for (const ledger of ids) {
      const due = JSON.parse(await api("GET", `/ledgers/${ledger}/due?within_days=14`));
      if (!Array.isArray(due) || due.length === 0) {
        out(`[${ledger}] nothing due in 14 days`);
        continue;
      }
      for (const bill of due) out(`[${ledger}] ${bill.account}  due ${bill.due_date ?? "?"}  ${owed(bill.owed)}`);
    }
    break;
  }
  case "details": {
    if (args.length < 2) fail("usage: review details LEDGER ACCOUNT [FIELD=VALUE ...] [-FIELD ...]");
    const [ledger, account, ...fields] = args;
    if (fields.length === 0) {
      const accounts = JSON.parse(await api("GET", `/ledgers/${ledger}/accounts`));
      const found = (Array.isArray(accounts) ? accounts : []).find((entry) => entry.name === account);
      if (found === undefined) fail(`no such account: ${account}`);
      const details = Object.entries(found.details ?? {});
      if (details.length === 0) out("no details set");
      else for (const [field, value] of details) out(`${field}: ${value}`);
      break;
    }
    const body = { set: {}, clear: [] };
    for (const field of fields) {
      if (field.startsWith("-")) body.clear.push(field.slice(1));
      else if (field.includes("=")) {
        const at = field.indexOf("=");
        body.set[field.slice(0, at)] = field.slice(at + 1);
      } else fail(`expected FIELD=VALUE or -FIELD, got: ${field}`);
    }
    await api("PUT", `/ledgers/${ledger}/accounts/${account}/details`, JSON.stringify(body));
    out("saved");
    break;
  }
  case "receipt": {
    if (args.length < 2) fail("usage: review receipt LEDGER FILE [TRANSACTION]");
    const [ledger, file, transaction] = args;
    let bytes;
    try {
      bytes = readFileSync(file);
    } catch {
      fail(`cannot read ${file}`);
    }
    const form = new FormData();
    form.append("file", new Blob([bytes]), basename(file));
    if (transaction) form.append("transaction", transaction);
    try {
      const stored = JSON.parse(await requestForm(`/ledgers/${encodeURIComponent(ledger)}/receipts`, form));
      out(`stored ${stored.path}${transaction ? ` and linked it to ${transaction}` : ""}`);
    } catch (error) {
      fail(error.message);
    }
    break;
  }
  case "unreceipt": {
    if (args.length < 2) fail("usage: review unreceipt LEDGER PATH");
    const result = JSON.parse(await api("DELETE", `/ledgers/${encodeURIComponent(args[0])}/receipts?path=${encodeURIComponent(args[1])}`));
    out(`removed; kept at ${result.trashed_to}`);
    break;
  }
  case "tools": {
    const found = JSON.parse(await api("GET", "/agent/capabilities"));
    const groups = found.tool_groups ?? {};
    const chosen = (process.env.CLAUDE_PLUGIN_OPTION_TOOL_GROUPS || "all").trim();
    const on = chosen === "" || chosen.toLowerCase().split(",").map((part) => part.trim()).includes("all")
      ? new Set(Object.keys(groups))
      : new Set(["core", ...chosen.toLowerCase().split(",").map((part) => part.trim())]);
    for (const [name, list] of Object.entries(groups)) out(`${on.has(name) ? "on " : "off"}  ${name} (${list.length}): ${list.join(", ")}`);
    out(`\nChosen: ${chosen}. Change it with /plugin configure beancount (Tool groups), then /reload-plugins. The core group is always on.`);
    break;
  }
  default:
    process.stderr.write(`${USAGE}\n`);
    process.exit(2);
}
