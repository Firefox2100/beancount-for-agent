import assert from "node:assert/strict";
import { test } from "node:test";

import { ApiError, configFromEnv, createClient, describeChange, grouped } from "../src/index.js";

/** A fetch stub that records requests and answers from a route table. */
function stub(routes) {
  const calls = [];
  const fakeFetch = async (url, init) => {
    const u = new URL(url);
    calls.push({ method: init.method, path: u.pathname, query: u.search, headers: init.headers, body: init.body });
    const answer = routes[`${init.method} ${u.pathname}`];
    if (!answer) return new Response(JSON.stringify({ detail: "no route" }), { status: 404 });
    return new Response(JSON.stringify(answer.body), { status: answer.status ?? 200 });
  };
  return { calls, fakeFetch };
}

test("config reads the environment and drops a blank token", () => {
  assert.deepEqual(configFromEnv({ BEANCOUNT_MCP_URL: "http://x:9/", BEANCOUNT_MCP_AUTH_TOKEN: " s3 " }), {
    baseUrl: "http://x:9",
    token: "s3",
  });
  assert.deepEqual(configFromEnv({ BEANCOUNT_MCP_AUTH_TOKEN: "" }), { baseUrl: "http://127.0.0.1:8000" });
});

test("requests carry the token and identification", async () => {
  const { calls, fakeFetch } = stub({ "GET /ledgers": { body: [{ id: "main" }] } });
  const client = createClient({ baseUrl: "http://s", token: "t", clientId: "claude-code", fetch: fakeFetch });
  assert.deepEqual(await client.ledgers(), [{ id: "main" }]);
  assert.equal(calls[0].headers.authorization, "Bearer t");
  assert.equal(calls[0].headers["x-actor"], "user");
  assert.equal(calls[0].headers["x-client-id"], "claude-code");
});

test("approve sends a JSON body, which the service requires", async () => {
  const { calls, fakeFetch } = stub({ "POST /ledgers/main/changes/c1/approve": { body: { id: "c1", status: "approved" } } });
  const client = createClient({ baseUrl: "http://s", fetch: fakeFetch });
  await client.approve("main", "c1");
  assert.equal(calls[0].body, '{"note":null}');
  assert.equal(calls[0].headers["content-type"], "application/json");
  assert.equal(calls[0].headers.authorization, undefined);
});

test("errors keep the status and the service's reason", async () => {
  const { fakeFetch } = stub({ "POST /ledgers/main/changes/c1/approve": { status: 409, body: { detail: "changed since" } } });
  const client = createClient({ baseUrl: "http://s", fetch: fakeFetch });
  await assert.rejects(client.approve("main", "c1"), (error) => {
    assert.ok(error instanceof ApiError);
    assert.equal(error.status, 409);
    assert.equal(error.detail, "changed since");
    return true;
  });
});

test("allPending gathers every ledger, oldest first", async () => {
  const { fakeFetch } = stub({
    "GET /ledgers": { body: [{ id: "a" }, { id: "b" }] },
    "GET /ledgers/a/changes": { body: [{ id: "2", created_at: "2026-02-01" }] },
    "GET /ledgers/b/changes": { body: [{ id: "1", created_at: "2026-01-01" }] },
  });
  const client = createClient({ baseUrl: "http://s", fetch: fakeFetch });
  assert.deepEqual((await client.allPending()).map((c) => c.id), ["1", "2"]);
});

test("describeChange shows the exact postings", () => {
  const text = describeChange({
    id: "c1",
    ledger_id: "main",
    status: "pending",
    note: "lunch",
    caller: { actor: "agent", client_id: "mcp", session_id: null },
    operation: {
      kind: "add_transaction",
      transaction: {
        date: "2026-03-01",
        payee: null,
        narration: "Lunch",
        postings: [
          { account: "Expenses:Food", units: { number: "12.50", currency: "USD" } },
          { account: "Assets:Cash", units: { number: "-12.50", currency: "USD" } },
        ],
      },
    },
  });
  assert.match(text, /from agent\/mcp/);
  assert.match(text, /add: 2026-03-01 Lunch/);
  assert.match(text, /Expenses:Food {2}12.50 USD/);
});

test("describeChange groups long numbers by thousands", () => {
  const text = describeChange({
    id: "c2", ledger_id: "main", status: "pending", note: null, caller: { actor: "agent", client_id: "mcp", session_id: null },
    operation: { kind: "add_transaction", transaction: { date: "2026-03-01", payee: null, narration: "Rent", postings: [
      { account: "Expenses:Rent", units: { number: "1234567.80", currency: "GBP" } },
      { account: "Assets:Bank", units: { number: "-1234567.80", currency: "GBP" } },
    ] } },
  });
  assert.match(text, /1,234,567.80 GBP/);
  assert.match(text, /-1,234,567.80 GBP/);
  assert.equal(grouped("999"), "999");
});

test("uploadReceipt sends the file as multipart and acts as the user", async () => {
  const seen = [];
  const client = createClient({
    baseUrl: "http://svc/",
    token: "t0k",
    actor: "user",
    fetch: async (url, init) => {
      seen.push({ url: String(url), init, file: init.body.get("file") });
      return new Response(JSON.stringify({ path: "documents/receipts/2026/ab-r.png", name: "ab-r.png", linked: false }), { status: 201 });
    },
  });
  const stored = await client.uploadReceipt("main", { name: "attached.png", type: "image/png", bytes: new Uint8Array([1, 2, 3]) });
  assert.equal(stored.path, "documents/receipts/2026/ab-r.png");
  assert.equal(seen[0].url, "http://svc/ledgers/main/receipts");
  assert.equal(seen[0].init.method, "POST");
  assert.equal(seen[0].init.headers["x-actor"], "user");
  assert.equal(seen[0].init.headers.authorization, "Bearer t0k");
  assert.equal(seen[0].init.headers["content-type"], undefined);
  assert.equal(seen[0].file.name, "attached.png");
  assert.equal(seen[0].file.type, "image/png");
  assert.equal(seen[0].file.size, 3);
  const refused = createClient({ baseUrl: "http://svc", fetch: async () => new Response(JSON.stringify({ detail: "not a supported receipt" }), { status: 422 }) });
  await assert.rejects(refused.uploadReceipt("main", { name: "a.exe", type: "x", bytes: new Uint8Array(1) }), (error) => error.status === 422 && /not a supported/.test(String(error.detail)));
});

test("describeChange tells a large proposal from its summary when the operation was left out", () => {
  const text = describeChange({
    id: "p1", ledger_id: "main", status: "pending", caller: { actor: "agent", client_id: "mcp" }, note: "March", operation: null,
    provenance: { kind: "import", ref: "abc", detail: "March" },
    summary: { operations: 40, first_date: "2026-03-01", last_date: "2026-03-01", moved: { GBP: "1234.50" }, lines: ["add 2026-03-01 Cafe -5 GBP"], more_lines: 39, accounts: ["Assets:Bank"], more_accounts: 2 },
  });
  assert.match(text, /source: import, abc, March/);
  assert.match(text, /40 entries, 2026-03-01, moving 1,234.50 GBP/);
  assert.match(text, /\.\.\. and 39 more/);
  assert.match(text, /touches: Assets:Bank and 2 more/);
});

test("a standing rule, account names and a grouped opening read plainly in review", () => {
  const change = (operation) => ({ id: "c1", ledger_id: "home", status: "pending", caller: { actor: "agent", client_id: "mcp" }, note: null, operation });
  const rule = describeChange(change({ kind: "set_profile_item", item: "preference", id: "default_card", value: { text: "Pay with the Rewards card" } }));
  assert.match(rule, /set standing rule default_card: "Pay with the Rewards card"/);
  const names = describeChange(change({ kind: "set_profile_item", item: "aliases", id: "Liabilities:BoC:Platinum", value: { names: ["BoC", "白金卡"] } }));
  assert.match(names, /other names for Liabilities:BoC:Platinum: BoC, 白金卡/);
  const grouped = describeChange(change({ kind: "batch", operations: [
    { kind: "open_account", account: "Expenses:Gifts", date: "2026-12-01" },
    { kind: "add_transaction", transaction: { date: "2026-12-01", payee: "Wise", narration: "", postings: [{ account: "Expenses:Gifts", units: { number: "78", currency: "GBP" } }, { account: "Assets:Bank", units: { number: "-78", currency: "GBP" } }] } },
  ] }));
  assert.ok(grouped.indexOf("open Expenses:Gifts") < grouped.indexOf("add: 2026-12-01 Wise"));
});

test("an approval token travels only on a request that says it is the person", async () => {
  const { calls, fakeFetch } = stub({ "GET /ledgers": { body: [{ id: "main" }] } });
  const user = createClient({ baseUrl: "http://s", approvalToken: "open-sesame", fetch: fakeFetch });
  await user.ledgers();
  assert.equal(calls[0].headers["x-approval-token"], "open-sesame");
  const agent = createClient({ baseUrl: "http://s", actor: "agent", approvalToken: "open-sesame", fetch: fakeFetch });
  await agent.ledgers();
  assert.equal(calls[1].headers["x-approval-token"], undefined);
  const plain = createClient({ baseUrl: "http://s", fetch: fakeFetch });
  await plain.ledgers();
  assert.equal(calls[2].headers["x-approval-token"], undefined);
});
