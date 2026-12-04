/**
 * One reviewable text block for a proposed change: who proposed it and the exact postings.
 *
 * @param {import("./client.js").PendingChange} change
 * @returns {string}
 */
export function describeChange(change) {
  const lines = [`${change.id}  [${change.ledger_id}]  ${change.status}`];
  const who = [change.caller?.actor, change.caller?.client_id].filter(Boolean).join("/");
  if (who) lines.push(`from ${who}`);
  if (change.note) lines.push(`note: ${change.note}`);
  if (change.provenance) {
    const p = change.provenance;
    lines.push(`source: ${[p.kind, p.ref, p.detail].filter(Boolean).join(", ")}`);
  }
  if (change.operation) {
    lines.push(...describeOperation(change.operation, ""));
  } else if (change.summary) {
    // A large change (an import) comes back as a summary: the entries themselves are fetched on request.
    const s = change.summary;
    const when = s.first_date ? (s.first_date === s.last_date ? s.first_date : `${s.first_date} to ${s.last_date}`) : "";
    lines.push(`${s.operations} entries${when ? `, ${when}` : ""}${Object.keys(s.moved ?? {}).length ? `, moving ${Object.entries(s.moved).map(([c, n]) => `${grouped(n)} ${c}`).join(" and ")}` : ""}`);
    lines.push(...s.lines.map((line) => `    ${line}`));
    if (s.more_lines) lines.push(`    ... and ${s.more_lines} more`);
    lines.push(`touches: ${s.accounts.join(", ")}${s.more_accounts ? ` and ${s.more_accounts} more` : ""}`);
  }
  return lines.join("\n");
}

/** @returns {string[]} */
function describeOperation(operation, indent) {
  const kind = operation.kind;
  if (kind === "add_transaction" || kind === "update_transaction") {
    const t = /** @type {any} */ (operation).transaction;
    const head = [t.date, t.payee, t.narration].filter(Boolean).join(" ");
    const verb = kind === "add_transaction" ? "add" : `update ${/** @type {any} */ (operation).id}`;
    return [`${indent}${verb}: ${head}`, ...t.postings.map((p) => `${indent}    ${posting(p)}`)];
  }
  if (kind === "batch") {
    return /** @type {any} */ (operation).operations.flatMap((member) => describeOperation(member, indent + "  "));
  }
  if (kind === "open_account") {
    const o = /** @type {any} */ (operation);
    return [`${indent}open ${o.account}${o.type ? ` (${o.type})` : ""}`];
  }
  if (kind === "set_profile_item") {
    const o = /** @type {any} */ (operation);
    if (o.value == null) return [`${indent}remove ${o.item} ${o.id}`];
    if (o.item === "preference") return [`${indent}set standing rule ${o.id}: "${o.value.text}"`];
    if (o.item === "aliases") return [`${indent}set other names for ${o.id}: ${(o.value.names ?? []).join(", ")}`];
    return [`${indent}set ${o.item} ${o.id}`];
  }
  if (kind === "close_account") return [`${indent}close ${/** @type {any} */ (operation).account}`];
  if (kind === "reconcile") {
    const o = /** @type {any} */ (operation);
    return [`${indent}reconcile ${o.account} to ${grouped(o.amount.number)} ${o.amount.currency} on ${o.date}`];
  }
  return [`${indent}${kind}`];
}

/**
 * A decimal written with commas between thousands (`-1,234,567.80`). Works on the text, so nothing passes through a float.
 *
 * @param {string | number} value
 * @returns {string}
 */
export function grouped(value) {
  const match = /^([+-]?)(\d+)(\.\d+)?$/.exec(String(value));
  if (!match) return String(value);
  const groups = [];
  for (let end = match[2].length; end > 0; end -= 3) groups.unshift(match[2].slice(Math.max(0, end - 3), end));
  return `${match[1]}${groups.join(",")}${match[3] ?? ""}`;
}

function posting(p) {
  const units = p.units ? `${grouped(p.units.number)} ${p.units.currency}` : "";
  const price = p.price ? ` @ ${grouped(p.price.number)} ${p.price.currency}` : "";
  return `${p.account}  ${units}${price}`.trimEnd();
}
