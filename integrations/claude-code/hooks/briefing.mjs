#!/usr/bin/env node
// SessionStart: tell the model what needs attention (bills due soon, proposals waiting for the user).
// Fails open: with the service down, or a request failing, the session just starts without it.
// Settings arrive as plugin options in the hook's environment.
let url = process.env.BEANCOUNT_MCP_URL || process.env.CLAUDE_PLUGIN_OPTION_URL || "http://127.0.0.1:8000";
while (url.endsWith("/")) url = url.slice(0, -1);
const token = process.env.BEANCOUNT_MCP_AUTH_TOKEN || process.env.CLAUDE_PLUGIN_OPTION_API_TOKEN || "";
// The briefing reads as the person so it sees the same ledger view; when the service asks for an approval token,
// that read has to carry it as well.
const approvalToken =
  process.env.BEANCOUNT_MCP_APPROVAL_TOKEN || process.env.CLAUDE_PLUGIN_OPTION_APPROVAL_TOKEN || "";
const head = {
  "x-actor": "user",
  ...(token ? { authorization: `Bearer ${token}` } : {}),
  ...(approvalToken ? { "x-approval-token": approvalToken } : {}),
};

async function get(path) {
  const response = await fetch(url + path, {
    headers: head,
    signal: AbortSignal.timeout(5000),
  });
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return await response.json();
}

async function post(path, body) {
  const response = await fetch(url + path, {
    method: "POST",
    headers: { "content-type": "application/json", ...head },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(5000),
  });
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return await response.json();
}

/** What is owed, per currency: `120.00 USD, 50.00 CNY`. */
const owed = (amounts) =>
  Object.entries(amounts ?? {})
    .map(([currency, value]) => `${value} ${currency}`)
    .join(", ");

/** Each extra is optional: a service without the route, or a slow one, just leaves its line out. */
async function extras(ledgers) {
  const lines = [];
  for (const { id } of Array.isArray(ledgers) ? ledgers : []) {
    if (typeof id !== "string" || id === "") continue;
    const base = `/ledgers/${encodeURIComponent(id)}`;
    const [recurring, checks, tax, guidance] = await Promise.all([
      get(`${base}/recurring`).catch(() => []),
      get(`${base}/checks`).catch(() => []),
      get(`${base}/tax/summary`).catch(() => null),
      get(`/agent/preferences?ledger=${encodeURIComponent(id)}`).catch(() => null),
    ]);
    // The user's own standing rules lead, because they decide how anything else in the session is recorded.
    for (const text of Object.values(guidance?.preferences ?? {})) lines.push(`Ledger ${id}: the user's standing rule: ${text}`);
    for (const [account, names] of Object.entries(guidance?.aliases ?? {})) {
      if (Array.isArray(names) && names.length > 0) lines.push(`Ledger ${id}: ${names.join(", ")} means ${account}.`);
    }
    for (const item of Array.isArray(recurring) ? recurring : []) {
      const late = (item.occurrences ?? []).filter((o) => o.status === "overdue");
      if (late.length > 0) lines.push(`Ledger ${id}: ${item.title} is overdue (${late.map((o) => o.date).join(", ")}) and not recorded yet.`);
    }
    const warnings = (Array.isArray(checks) ? checks : []).filter((f) => f.severity === "warning");
    for (const finding of warnings.slice(0, 5)) lines.push(`Ledger ${id}: worth a look: ${finding.title}.`);
    if (warnings.length > 5) lines.push(`Ledger ${id}: and ${warnings.length - 5} more findings (get_checks).`);
    const isa = (tax?.allowances ?? []).find((a) => a.name === "ISA subscriptions" && a.remaining != null);
    if (isa) lines.push(`Ledger ${id}: ISA allowance for ${tax.year}: ${isa.remaining} left of ${isa.limit}.`);
    const forecast = await post(`${base}/analytics/forecast`, { horizon_days: 30, paths: 200 }).catch(() => null);
    if (forecast?.lowest && Number(forecast.lowest.low) < 0) {
      lines.push(`Ledger ${id}: the 30-day forecast can dip to ${forecast.lowest.low} (bad case) around ${forecast.lowest.date_of_middle_low}; use get_forecast before agreeing to a large payment.`);
    }
  }
  return lines;
}

try {
  // The hook's input is not needed: the briefing only reports what the service already knows.
  for await (const _ of process.stdin) void _;

  const ledgers = await get("/ledgers");
  const lines = [];
  for (const { id } of Array.isArray(ledgers) ? ledgers : []) {
    if (typeof id !== "string" || id === "") continue;
    const pending = await get(`/ledgers/${encodeURIComponent(id)}/changes?status=pending`).catch(() => []);
    const waiting = Array.isArray(pending) ? pending.length : 0;
    if (waiting > 0) lines.push(`Ledger ${id}: ${waiting} proposal(s) waiting for the user's approval.`);
    const due = await get(`/ledgers/${encodeURIComponent(id)}/due?within_days=7`).catch(() => []);
    for (const bill of Array.isArray(due) ? due : []) {
      lines.push(`Ledger ${id}: ${bill.account} is due ${bill.due_date ?? "soon"}, owing ${owed(bill.owed)}.`);
    }
  }
  lines.push(...(await extras(ledgers)));
  if (lines.length > 0) {
    process.stdout.write(
      JSON.stringify({
        hookSpecificOutput: { hookEventName: "SessionStart", additionalContext: `Finance status:\n${lines.join("\n")}\n` },
      }),
    );
  }
} catch {
  // Fails open: a session start is not the place to report a missing service.
}
