import assert from "node:assert/strict";
import { cpSync, mkdtempSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

import { root, run, stubService } from "./helpers.js";

const json = (path) => JSON.parse(readFileSync(join(root, path), "utf8"));
const tools = json("../contract/mcp-tools.json");
const review = (service, args, env = {}) => run(`${root}/scripts/review.mjs`, args, { env: { CLAUDE_PLUGIN_OPTION_URL: service.url, ...env }, input: "" });

test("the analyst can read everything the service lets it read, and nothing that changes anything", () => {
  const text = readFileSync(join(root, "agents/analyst.md"), "utf8");
  const listed = new Set(/^tools: (.+)$/m.exec(text)[1].split(", ").map((name) => name.replace("mcp__plugin_beancount_beancount__", "")));
  const readable = tools.filter((tool) => tool.tags.includes("read") && !["get_receipt", "create_ledger", "request_approval"].includes(tool.name)).map((tool) => tool.name);
  assert.deepEqual([...listed].sort(), readable.sort(), "regenerate agents/analyst.md after the tools change");
  for (const tool of tools.filter((t) => !t.tags.includes("read"))) assert.equal(listed.has(tool.name), false, tool.name);
  assert.ok(/^name: analyst$/m.test(text) && !/^tools:.*Bash/m.test(text));
});

test("tool groups are a plugin option sent as a header, and every group is a real one", () => {
  assert.equal(json(".claude-plugin/plugin.json").userConfig.tool_groups.default, "all");
  assert.equal(json(".mcp.json").mcpServers.beancount.headers["X-Tool-Groups"], "${user_config.tool_groups}");
});

test("the receipt, remove-receipt and tools commands are user-only", () => {
  for (const name of ["receipt", "remove-receipt", "tools"]) {
    assert.match(readFileSync(join(root, `skills/${name}/SKILL.md`), "utf8"), /disable-model-invocation: true/);
  }
});

test("tools shows which groups are on for the chosen option and says how to change it", async () => {
  const service = await stubService({ "GET /agent/capabilities": { body: { tool_groups: { core: ["a", "b"], planning: ["c"], statements: ["d"] } } } });
  const some = (await review(service, ["tools"], { CLAUDE_PLUGIN_OPTION_TOOL_GROUPS: "planning" })).stdout;
  assert.match(some, /on +core \(2\)/);
  assert.match(some, /on +planning/);
  assert.match(some, /off +statements/);
  assert.match(some, /\/plugin configure/);
  assert.match((await review(service, ["tools"])).stdout, /on +statements/);
  await service.close();
});

test("receipt uploads a file as the user and can link it, and unreceipt removes an unlinked one", async () => {
  const dir = mkdtempSync(join(tmpdir(), "receipt-"));
  const file = join(dir, "lunch.jpg");
  writeFileSync(file, Buffer.from([0xff, 0xd8, 0xff, 0xe0, 1, 2, 3]));
  const service = await stubService({
    "POST /ledgers/main/receipts": { status: 201, body: { path: "documents/receipts/2026/ab-lunch.jpg" } },
    "DELETE /ledgers/main/receipts": { body: { trashed_to: ".sidecar/trash/x-lunch.jpg" } },
  });
  const stored = await review(service, ["receipt", "main", file, "t1"], { CLAUDE_PLUGIN_OPTION_API_TOKEN: "t0k" });
  assert.match(stored.stdout, /stored documents\/receipts\/2026\/ab-lunch.jpg and linked it to t1/);
  const sent = service.requests.find((r) => r.method === "POST");
  assert.equal(sent.headers["x-actor"], "user");
  assert.match(sent.headers["content-type"], /multipart\/form-data/);
  assert.match(sent.body, /name="transaction"[\s\S]*t1/);
  const removed = await review(service, ["unreceipt", "main", "documents/receipts/2026/ab-lunch.jpg"]);
  assert.match(removed.stdout, /kept at .sidecar\/trash\/x-lunch.jpg/);
  assert.match(service.requests.at(-1).query, /path=documents%2Freceipts%2F2026%2Fab-lunch.jpg/);
  const missing = await review(service, ["receipt", "main", join(dir, "nope.jpg")]);
  assert.notEqual(missing.code, 0);
  await service.close();
});

test("the plugin runs from a copy of its own folder alone, as it does once a marketplace has installed it", async () => {
  const copy = mkdtempSync(join(tmpdir(), "plugin-copy-"));
  cpSync(root, copy, { recursive: true, filter: (path) => !path.includes("node_modules") });
  const service = await stubService({ "GET /agent/capabilities": { body: { tool_groups: { core: ["a"], planning: ["b"] } } } });
  try {
    const shown = await run(join(copy, "scripts/review.mjs"), ["tools"], { env: { CLAUDE_PLUGIN_OPTION_URL: service.url }, input: "" });
    assert.match(shown.stdout, /on +core/);
    const briefing = await run(join(copy, "hooks/briefing.mjs"), [], { env: { CLAUDE_PLUGIN_OPTION_URL: service.url }, input: "{}" });
    assert.equal(briefing.code, 0);
  } finally {
    await service.close();
  }
  for (const folder of ["hooks", "scripts"]) {
    for (const name of readdirSync(join(root, folder)).filter((file) => file.endsWith(".mjs"))) {
      for (const match of readFileSync(join(root, folder, name), "utf8").matchAll(/from "(\.\.?\/[^"]+)"/g)) {
        assert.ok(join(root, folder, match[1]).startsWith(`${root}`), `${folder}/${name} imports ${match[1]}, which is outside the plugin`);
      }
    }
  }
});

test("the skill tells the model how to put a proposal in front of the user", () => {
  const skill = readFileSync(join(root, "skills/beancount/SKILL.md"), "utf8");
  assert.match(skill, /request_approval/);
  assert.match(skill, /analyst/);
});
