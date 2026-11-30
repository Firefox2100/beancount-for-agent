---
title: Codex
---

The desktop-local plugin in `integrations/codex` packages the Beancount MCP connection, finance instructions and an onboarding check for human approval. It uses the portable Agent Plugins layout and the locally published endpoint, `http://127.0.0.1:8421/mcp`.

## Before installing

Run the service with MCP enabled and a bearer token. The plugin declares bearer API-key authentication, so Codex asks for the token during connection setup and injects it at the MCP transport boundary. The token is not part of the plugin archive, project configuration, instructions or agent environment. If the service is not on the default loopback URL, change the `url` in `integrations/codex/mcp.json` before installing.

Register the repository root as a local Codex marketplace, install `beancount-mcp`, complete its connection setup and run its setup skill. Start a new chat after changing or reinstalling the package because an existing chat does not reload plugin tools.

## Tools and instructions

The `beancount` skill carries the same guidance as the Claude Code and DeepSeek Harness plugins (a test keeps the three in step): recording and looking up finances, splitting receipts, spending breakdowns, forecasts, tax, holdings and debt plans. What differs is only what the harness can do: Codex cannot store a chat attachment as a receipt, so receipts are stored in the web interface first.

The portable connection intentionally contains no credential helper or token-bearing environment-variable reference. Credential storage is owned by Codex on every supported desktop platform.

## Human approval

`request_approval` uses MCP elicitation, so it works in a client that can ask the user from inside a tool call. Claude Code on current MCP versions cannot (the call fails and nothing is approved, which the service treats as a client without elicitation), so the Claude plugin approves through its own permission prompt instead. The service loads the pending proposal, puts its exact stored operation in the prompt and commits only when the elicitation returns an explicit true answer. The model supplies the proposal id but cannot write the prompt or its contents. Decline, cancel, an unavailable prompt, a stale proposal or a different client session leaves it pending.

Keep Codex's approval reviewer human:

```toml
approval_policy = { granular = { mcp_elicitations = true } }
approvals_reviewer = "user"

[plugins."beancount-mcp@beancount-for-agent".mcp_servers.beancount]
enabled = true
default_tools_approval_mode = "auto"

[plugins."beancount-mcp@beancount-for-agent".mcp_servers.beancount.tools.request_approval]
approval_mode = "approve"
```

If you already use a granular approval policy, merge `mcp_elicitations = true` into it instead of replacing unrelated settings. Do not use `approvals_reviewer = "auto_review"` for financial approval. The per-tool `approve` mode means the tool call itself does not ask a redundant first question; the server-owned elicitation remains the decision that can commit the proposal.

## Check the connection

In a new chat, ask Codex to list ledgers or accounts. For an end-to-end approval test, ask it to create a harmless proposal, inspect the exact operation shown by the elicitation, and cancel once to confirm that it remains pending. Approve only a proposal you actually want recorded. Pending proposals, full proposal details and resolved history remain available through the tools and web interface.
