// What the review script shares: where the service is, the token, one request function and the text that shows a
// proposal. Never imported by anything the agent can run.
import { readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

function withoutTrailingSlashes(value) {
  let end = value.length;
  while (end > 0 && value[end - 1] === "/") end -= 1;
  return value.slice(0, end);
}

const url = withoutTrailingSlashes(
  process.env.BEANCOUNT_MCP_URL || process.env.CLAUDE_PLUGIN_OPTION_URL || "http://127.0.0.1:8000",
);

/** The token file is either `BEANCOUNT_MCP_AUTH_TOKEN=…`, or the service's env file: its first bare non-comment line. */
function tokenFromFile(file) {
  let text;
  try {
    text = readFileSync(file, "utf8");
  } catch {
    return "";
  }
  const lines = text.split(/\r?\n/);
  for (const line of lines) {
    const match = /^BEANCOUNT_MCP_AUTH_TOKEN=(.*)$/.exec(line);
    const value = match?.[1].replace(/\s+/g, "") ?? "";
    if (value !== "") return value;
  }
  for (const line of lines) {
    if (/^[^#=\s]+$/.test(line)) return line.replace(/\s+/g, "");
  }
  return "";
}

const token =
  process.env.BEANCOUNT_MCP_AUTH_TOKEN ||
  process.env.CLAUDE_PLUGIN_OPTION_API_TOKEN ||
  tokenFromFile(process.env.BEANCOUNT_MCP_TOKEN_FILE || join(homedir(), ".config", "beancount-mcp", "token"));

/**
 * Only needed when the service was started with BEANCOUNT_MCP_APPROVAL_TOKEN: then a request that says it is the
 * person must carry it too, and every command here speaks as the person.
 */
const approvalToken =
  process.env.BEANCOUNT_MCP_APPROVAL_TOKEN || process.env.CLAUDE_PLUGIN_OPTION_APPROVAL_TOKEN || "";

/** The service's own words for a refusal, whether it answered with `{detail}` or with plain text. */
function reason(text) {
  try {
    const detail = JSON.parse(text).detail;
    if (typeof detail === "string") return detail;
    if (detail !== undefined && detail !== null) return JSON.stringify(detail);
  } catch {
    // Not JSON: say what it said.
  }
  return text;
}

/** request METHOD PATH [JSON]: the body as text, or an Error carrying the service's reason. */
export async function request(method, path, body) {
  const headers = { "x-actor": "user", "x-client-id": "claude-code-review" };
  if (token !== "") headers.authorization = `Bearer ${token}`;
  if (approvalToken !== "") headers["x-approval-token"] = approvalToken;
  if (body !== undefined) headers["content-type"] = "application/json";
  let response;
  try {
    response = await fetch(url + path, { method, headers, body, signal: AbortSignal.timeout(15000) });
  } catch {
    throw new Error(`cannot reach ${url}`);
  }
  const text = await response.text();
  if (response.status >= 400) throw new Error(`${response.status}: ${reason(text)}`);
  return text;
}

/** requestForm PATH FormData: a file upload as the user. */
export async function requestForm(path, form) {
  const headers = { "x-actor": "user", "x-client-id": "claude-code-review" };
  if (token !== "") headers.authorization = `Bearer ${token}`;
  if (approvalToken !== "") headers["x-approval-token"] = approvalToken;
  let response;
  try {
    response = await fetch(url + path, { method: "POST", headers, body: form, signal: AbortSignal.timeout(30000) });
  } catch {
    throw new Error(`cannot reach ${url}`);
  }
  const text = await response.text();
  if (response.status >= 400) throw new Error(`${response.status}: ${reason(text)}`);
  return text;
}

export { url, token, approvalToken, reason };

const posting = ({ account, units, price }) =>
  `    ${account}  ${units ? `${units.number} ${units.currency}` : ""}${price ? ` @ ${price.number} ${price.currency}` : ""}`;

/** One operation as reviewable lines, indented under the proposal. */
function operationLines(operation, prefix) {
  switch (operation?.kind) {
    case "add_transaction":
    case "update_transaction": {
      const transaction = operation.transaction ?? {};
      const label = operation.kind === "add_transaction" ? "add" : `update ${operation.id}`;
      const head = [transaction.date, transaction.payee, transaction.narration]
        .filter((value) => value !== null && value !== undefined && value !== "")
        .join(" ");
      const postings = (transaction.postings ?? []).map((entry) => `${prefix}${posting(entry)}`);
      return [`${prefix}${label}: ${head}`, ...postings];
    }
    case "batch":
      return (operation.operations ?? []).flatMap((entry) => operationLines(entry, `${prefix}  `));
    case "open_account":
      return [`${prefix}open ${operation.account}${operation.type ? ` (${operation.type})` : ""}`];
    case "close_account":
      return [`${prefix}close ${operation.account}`];
    case "reconcile":
      return [
        `${prefix}reconcile ${operation.account} to ${operation.amount.number} ${operation.amount.currency} on ${operation.date}`,
      ];
    default:
      return [`${prefix}${operation?.kind ?? ""}`];
  }
}

/** One proposal as reviewable text. */
export function format(change) {
  const caller = [change.caller?.actor, change.caller?.client_id]
    .filter((value) => value !== null && value !== undefined && value !== "")
    .join("/");
  const lines = [`${change.id}  [${change.ledger_id}]  ${change.status}`, `from ${caller}`];
  if (change.note) lines.push(`note: ${change.note}`);
  return [...lines, ...operationLines(change.operation, "")].join("\n");
}

