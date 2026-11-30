---
title: Codex
---

The desktop-local plugin in `integrations/codex` packages the Beancount MCP connection, finance instructions and an onboarding check for human approval. It includes the current Codex compatibility layout plus a portable MCP manifest and uses the locally published endpoint, `http://127.0.0.1:8421/mcp`.

## Before installing

**This integration is optional and needs TLS.** Codex's connection uses OAuth, and identity providers only redirect to HTTPS addresses, so the service must be reachable over HTTPS (a reverse proxy in front of it) and `BEANCOUNT_MCP_PUBLIC_URL` must be that address. A deployment that does not use Codex should leave `BEANCOUNT_MCP_OIDC_ENABLED` at its default, `false`: everything else (the API, the web interface, Claude Code, DeepSeek Harness) keeps using the ordinary bearer token, and OIDC mode protects only `/mcp` besides.

Run the service with MCP and OIDC enabled. The plugin declares OAuth discovery, so Codex signs the user in through the configured upstream OIDC provider and stores the resulting MCP tokens. The service accepts only the configured identity claim and value. If the service is not on the default loopback URL, change the URL in both `integrations/codex/mcp.json` and `integrations/codex/.mcp.json` before installing.

You do not need to clone anything. Add the repository as a Codex marketplace, pinned to the release that matches your service, and install the plugin:

```bash
codex plugin marketplace add Firefox2100/beancount-for-agent --ref v1.0.0
codex plugin add beancount-mcp@beancount-for-agent
```

The plugin carries the same version as the service. Complete its connection setup and run its setup skill. Start a new chat after changing or reinstalling the package because an existing chat does not reload plugin tools.

## Tools and instructions

The `beancount` skill carries the same guidance as the Claude Code and DeepSeek Harness plugins (a test keeps the three in step): recording and looking up finances, splitting receipts, spending breakdowns, forecasts, tax, holdings and debt plans. What differs is only what the harness can do: Codex cannot store a chat attachment as a receipt, so receipts are stored in the web interface first.

The connection intentionally contains no credential helper or token-bearing environment-variable reference. Credential storage is owned by Codex on every supported desktop platform.

## Human approval

`request_approval` uses MCP elicitation, the same mechanism the Claude Code plugin uses (on the newest MCP versions the service returns the question and the client calls again with your answer; on older ones it asks in the middle of the call). The service loads the pending proposal, puts its exact stored operation in the prompt and commits only when the elicitation returns an explicit true answer. The model supplies the proposal id but cannot write the prompt or its contents. Decline, cancel, an unavailable prompt, a stale proposal or a different client session leaves it pending.

Keep Codex's approval reviewer human:

```toml
approval_policy = { granular = { sandbox_approval = true, rules = true, request_permissions = true, mcp_elicitations = true } }
approvals_reviewer = "user"

[plugins."beancount-mcp@beancount-for-agent".mcp_servers.beancount]
enabled = true
default_tools_approval_mode = "auto"

[plugins."beancount-mcp@beancount-for-agent".mcp_servers.beancount.tools.request_approval]
approval_mode = "approve"
```

If you already use a granular approval policy, merge `mcp_elicitations = true` into it instead of replacing unrelated settings. Codex requires all four fields (`sandbox_approval`, `rules`, `request_permissions`, `mcp_elicitations`) to be present: a table with fewer fails to load with `missing field`, and then no `codex` command works. `true` means that category may still prompt you. Do not use `approvals_reviewer = "auto_review"` for financial approval. The per-tool `approve` mode means the tool call itself does not ask a redundant first question; the server-owned elicitation remains the decision that can commit the proposal.

## Check the connection

In a new chat, ask Codex to list ledgers or accounts. For an end-to-end approval test, ask it to create a harmless proposal, inspect the exact operation shown by the elicitation, and cancel once to confirm that it remains pending. Approve only a proposal you actually want recorded. Pending proposals, full proposal details and resolved history remain available through the tools and web interface.
