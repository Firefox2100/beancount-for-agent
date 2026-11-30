---
name: setup-beancount
description: Configure and verify the local Beancount plugin for Codex, including its MCP connection and human-only elicitation approval settings.
---

# Set up Beancount in Codex

This desktop-local plugin expects the service at `http://127.0.0.1:8421/mcp`. Confirm the service is running with MCP enabled. If it uses another address, update the plugin's `mcp.json` before installing.

The service must have OIDC enabled and must be configured to accept exactly the owner's chosen identity claim and value. Complete the OAuth login in Codex; never ask the user to paste an access token, refresh token, client secret or service bearer token into chat or project files.

Human approval requires Codex to surface MCP elicitation and route it to the user. In the user's Codex configuration, use:

```toml
approval_policy = { granular = { sandbox_approval = true, rules = true, request_permissions = true, mcp_elicitations = true } }
approvals_reviewer = "user"

[plugins."beancount-mcp@beancount-for-agent".mcp_servers.beancount]
enabled = true
default_tools_approval_mode = "auto"

[plugins."beancount-mcp@beancount-for-agent".mcp_servers.beancount.tools.request_approval]
approval_mode = "approve"
```

If the user already has a granular approval policy, merge `mcp_elicitations = true` into its existing `granular` table instead of replacing the other categories. Codex requires all four fields (`sandbox_approval`, `rules`, `request_permissions`, `mcp_elicitations`) to be present: a table with fewer fails to load with `missing field`, and then no `codex` command works. `true` means that category may still prompt you.

Do not select `auto_review` for financial elicitation: approving a proposal is a human decision. The `request_approval` tool performs its own user elicitation, so its tool-call approval is `approve` to avoid asking twice before the proposal form appears.

After changing plugin files or configuration, start a new Codex chat. Verify the connection with `list_ledgers`, then create a harmless proposal only if the user asks. A successful approval test must show the exact server-stored operation and return `approved`; cancellation must leave it `pending`.
