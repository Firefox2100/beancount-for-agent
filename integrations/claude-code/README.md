# Claude Code plugin

Connects Claude Code to a running beancount-mcp service (started with `MCP_ENABLED=true`).

- **MCP**: `.mcp.json` connects to `<url>/mcp` with the service token, both set as plugin options (`url`, `api_token`). The token is stored as a sensitive option and reaches only the MCP connection and the hooks, not the agent's shell.
- **Skill** (`skills/beancount`): how the agent should record and look up finances.
- **Guard** (`hooks/guard.mjs`, PreToolUse): refuses file and shell tools that touch ledger files, the sidecar, the token or the service settings. Set `BEANCOUNT_MCP_GUARD_PATHS` to also protect the data folder, separated by the platform's path separator (`:` on macOS and Linux, `;` on Windows).
- **Briefing** (`hooks/briefing.mjs`, SessionStart): proposals waiting and bills due within a week. Fails open.
- **Review commands**, user-only (`disable-model-invocation`): `/beancount:pending`, `/beancount:approve LEDGER ID`, `/beancount:reject LEDGER ID [REASON]`, `/beancount:due`. They run `scripts/review.mjs`, which calls the REST API. The script is deliberately not in `bin/`, which Claude Code puts on the agent's PATH.

- **In-session approval** (`hooks/approval.mjs`): the model calls `request_approval`; the hook shows you the exact postings in the permission prompt and approves only on your yes, and only in `default` and `acceptEdits` modes. See the guide in `docs/docs/guides/claude-code.md`.
- **Analyst subagent** (`agents/analyst.md`): read tools only, for long questions. Its tool list is checked against the contract.
- **Tool groups**: the `tool_groups` option is sent as `X-Tool-Groups`; `/beancount:tools` shows what is on.
- **More user-only commands**: `/beancount:receipt`, `/beancount:remove-receipt`, `/beancount:tools`.

Needs Node 18 or newer on macOS, Linux and Windows, and nothing else: the hooks and the review script use Node's own `fetch`, so there is no `curl` and no `jq` to install. The hooks are invoked as `node "…/guard.mjs"`, which is the form that Windows' `cmd.exe`, PowerShell, Git Bash and a POSIX shell all run; Windows cannot execute a `.sh` script.

Tests: `pnpm test` from the repository root, or `node --test "test/*.test.js"` in this folder.

`updatedInput` is confirmed to reach plugin MCP tools (spike-tested), so a hook can inject `ledger` into a call; with one ledger it is unnecessary and nothing uses it yet.
