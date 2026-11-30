import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const root = new URL("../", import.meta.url);
const contractRoot = new URL("../../contract/", import.meta.url);
const json = (name) => JSON.parse(readFileSync(new URL(name, root), "utf8"));
const text = (name) => readFileSync(new URL(name, root), "utf8");

test("portable MCP manifest declares OAuth without embedding credentials", () => {
  const server = json("mcp.json").mcpServers.beancount;
  assert.equal(server.type, "streamable-http");
  assert.equal(server.url, "http://127.0.0.1:8421/mcp");
  assert.deepEqual(server.extensions["com.openai"].auth, { type: "oauth", client: { mode: "cimd" } });
  assert.doesNotMatch(JSON.stringify(server), /BEANCOUNT_MCP_AUTH_TOKEN|Authorization|Bearer\s+\S+/);
});

test("current Codex compatibility manifest declares OAuth without credential helpers", () => {
  const marketplace = JSON.parse(
    readFileSync(new URL("../../../.agents/plugins/marketplace.json", import.meta.url), "utf8"),
  );
  const plugin = json(".codex-plugin/plugin.json");
  const config = readFileSync(new URL("../../../.codex/config.toml", import.meta.url), "utf8");

  assert.equal(marketplace.plugins[0].name, plugin.name);
  assert.equal(marketplace.plugins[0].source.path, "./integrations/codex");
  assert.equal(marketplace.plugins[0].policy.authentication, "ON_INSTALL");
  const compatibilityPlugin = json(".codex-plugin/plugin.json");
  const compatibilityServer = json(".mcp.json").mcpServers.beancount;
  assert.equal(compatibilityPlugin.mcpServers, "./.mcp.json");
  assert.equal(compatibilityPlugin.onboardingSkill, "./skills/setup/SKILL.md");
  assert.equal(compatibilityServer.oauth_resource, "http://127.0.0.1:8421/mcp");
  assert.doesNotMatch(config, /\[mcp_servers\.beancount\]/);
  assert.doesNotMatch(config, /http_headers_helper|BEANCOUNT_MCP_AUTH_TOKEN|Authorization|Bearer\s+\S+/);
  assert.doesNotMatch(JSON.stringify({ marketplace, plugin }), /BEANCOUNT_MCP_AUTH_TOKEN|Authorization|Bearer\s+\S+/);
});

test("setup keeps financial elicitation human-only", () => {
  const setup = text("skills/setup/SKILL.md");
  assert.match(setup, /mcp_elicitations = true/);
  assert.match(setup, /approvals_reviewer = "user"/);
  assert.match(setup, /request_approval/);
  assert.match(setup, /approval_mode = "approve"/);
  assert.match(setup, /Do not select `auto_review`/);
});

test("finance skill treats approval as a proposal result, not an agent action", () => {
  const skill = text("skills/beancount/SKILL.md");
  assert.match(skill, /user—not you—chooses the answer/);
  assert.match(skill, /only an `approved` result as committed/);
  assert.match(skill, /Never retry an approval request unless the user asks/);
  assert.match(skill, /Never read or edit ledger files/);
});

test("approval tool contract exposes elicitation without an agent resolution tool", () => {
  const tools = JSON.parse(readFileSync(new URL("mcp-tools.json", contractRoot), "utf8"));
  const approval = tools.find((tool) => tool.name === "request_approval");

  assert.ok(approval);
  assert.equal(approval.readOnly, false);
  assert.deepEqual(approval.tags, ["approve"]);
  assert.match(approval.description, /exact stored operation/);
  assert.match(approval.description, /Declining or cancelling leaves it pending/);
  assert.equal(tools.some((tool) => /^(approve|reject)_/.test(tool.name)), false);
});

test("the finance skill names every tool the Claude Code skill names, and nothing Claude-only", () => {
  const claude = readFileSync(new URL("../../claude-code/skills/beancount/SKILL.md", import.meta.url), "utf8");
  const codex = text("skills/beancount/SKILL.md");
  const tools = new Set(JSON.parse(readFileSync(new URL("mcp-tools.json", contractRoot), "utf8")).map((tool) => tool.name));
  const named = (skill) => new Set([...skill.matchAll(/\b([a-z]+_[a-z_]+)\b/g)].map((match) => match[1]).filter((name) => tools.has(name)));
  const [fromClaude, fromCodex] = [named(claude), named(codex)];
  assert.deepEqual([...fromClaude].filter((name) => !fromCodex.has(name)), [], "in the Claude skill but not the Codex one");
  assert.deepEqual([...fromCodex].filter((name) => !fromClaude.has(name)), [], "in the Codex skill but not the Claude one");
  assert.doesNotMatch(codex, /analyst|\/beancount:|receipt "attached"/);
});

test("the finance skill covers the analysis tools the service offers", () => {
  const codex = text("skills/beancount/SKILL.md");
  for (const name of ["get_forecast", "get_breakdown", "get_tax_summary", "get_debt_plan", "get_holdings", "get_patterns", "calculate"]) {
    assert.ok(codex.includes(name), name);
  }
});
