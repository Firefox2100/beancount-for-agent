---
title: Claude Code
---

The plugin in `integrations/claude-code` gives Claude Code the MCP connection, a skill that explains how the books are modelled, a guard hook, a session briefing, and **user-only** commands to review proposals. It is made of Node scripts and JSON. On macOS, Linux and Windows, it needs Node 18 or newer but does not need `curl` or `jq`.

## Install

The repository contains a marketplace file at `.claude-plugin/marketplace.json`. Add it and install the plugin. To use it only in one project, use local scope:

```bash
cd /path/to/beancount-for-agent
claude plugin marketplace add ./ --scope local
claude plugin install beancount@beancount-mcp --scope local
```

**Scopes.** `user` enables a plugin everywhere, `project` records it in the project's committed settings, and `local` records it for you in that project only. For a finance setup, local scope in one folder keeps the finance prompts out of your coding projects, and keeps the options (and the token) out of a committed file.

## Configure

The plugin has three options, set once:

| Option | Meaning |
| --- | --- |
| `url` | Where the service listens, for example `http://127.0.0.1:8421`. |
| `api_token` | The service token. It is a *sensitive* option, stored outside the settings files. |
| `tool_groups` | Which groups of tools Claude is offered: `all` (the default), or names separated by commas from `planning`, `statements`, `receipts` and `setup`. The `core` group is always on. |

Set them with `/plugin configure beancount@beancount-mcp` in Claude Code, or from a terminal:

```bash
printf '{"url":"http://127.0.0.1:8421","api_token":"<token>"}' \
  | claude plugin configure beancount@beancount-mcp --values-stdin
```

Restart Claude Code, or run `/reload-plugins`, and check `/mcp` for `beancount` connected.

## What it adds

- `.mcp.json` connects to `<url>/mcp` with the token. The token reaches only the MCP connection and the plugin's hooks, not the agent's shell.
- The `beancount` skill explains how to record and look up finances and how the books are modelled: accounts, double entry, account types, currencies, open items and balance checks. It tells the model that every write is a proposal and that it cannot approve one.
- `hooks/guard.mjs` runs before tools. It refuses `Bash`, `Read`, `Write`, `Edit`, `Glob` and `Grep` calls that touch ledger files, the sidecar, the token or service settings. For shell commands it checks the whole command. For file tools it checks only the target path, never the text being written, so source code may still mention a ledger file. Set `BEANCOUNT_MCP_GUARD_PATHS` in Claude Code's environment to protect more paths, such as the data folder: separate them with `:` on macOS and Linux, `;` on Windows. Without readable input the guard lets the call through.
- `hooks/briefing.mjs` runs at session start. It tells the model how many proposals are waiting, what is due within a week, recurring items that are overdue, what the books check finds worth a look, how much of this year's ISA allowance is left and, only when the 30-day forecast can go below zero, a warning. Each part is optional: a part that cannot be read is left out, and if the service is down the session starts without the briefing.
- The `analyst` subagent can only read. Long questions (a forecast with a breakdown, a tax year, a debt plan) go to it, so the long output stays out of your main conversation and you get the answer. It cannot record, change or approve anything.
- Tool groups. The plugin sends your `tool_groups` choice with the connection (the `X-Tool-Groups` header), and the service offers only those groups, and refuses calls to the rest. Nothing is held on the service between sessions. `/beancount:tools` shows which groups are on; to change them run `/plugin configure beancount@beancount-mcp`, then `/reload-plugins`. The groups match the DSH plugin's switches: its *record* group is the proposing tools in `core`, `statements` and `setup`, and its *analysis* group is `planning`.

## Approving in the conversation

After proposing, the model can call `request_approval` with the proposal's id. A hook (not the model) then fetches the proposal from the service and asks you in Claude Code's own permission prompt, showing the exact entries. **Yes** approves it as you and the model is told; **No** leaves it waiting. The model decides only *which* of its pending proposals to put in front of you: the question, the entries and the answer come from the service and from you.

The service's `request_approval` also tries an MCP elicitation, which is how Codex asks. Claude Code cannot answer one on current MCP versions, so that part fails harmlessly (nothing is approved, and the proposal is returned as pending) and the hook above is what asks you. If a future Claude Code answers elicitation too, the hook notices the proposal is already approved and says so instead of approving twice.

Safeguards:

- The prompt always appears, even if you have allowed the tool, because it is asked by the hook.
- It works only in the `default` and `acceptEdits` permission modes. In `auto`, `plan`, `dontAsk` or bypass modes a prompt can be answered without a person, so nothing is approved and you use `/beancount:approve` or the web interface instead.
- Approval happens only if the hook asked in that same call (a signed marker proves it), so the model cannot reach it by calling the tool some other way.
- If the proposal is no longer pending, nothing is asked.

## Reviewing proposals

These commands exist only for you; the model cannot invoke them:

| Command | Does |
| --- | --- |
| `/beancount:pending` | Lists pending proposals with their exact postings. |
| `/beancount:approve LEDGER ID` | Approves one. |
| `/beancount:reject LEDGER ID [REASON]` | Rejects one, with an optional reason. |
| `/beancount:due` | Shows statements and bills due in the next two weeks. |
| `/beancount:receipt LEDGER FILE [TRANSACTION]` | Stores a receipt file from your computer, and links it to a transaction when you name one. |
| `/beancount:remove-receipt LEDGER PATH` | Removes a stored receipt no entry links to. It goes to the ledger's trash folder. |
| `/beancount:tools` | Shows which tool groups are on and how to change them. |

They run `scripts/review.mjs` inside the plugin, which calls the REST API as you. The script is deliberately not in the plugin's `bin/` folder, because Claude Code puts a plugin's `bin/` on the agent's `PATH`. You can also use the [web interface](web-interface.md) instead.

## Bank details from a terminal

Anything you type in the chat is seen by the agent, so bank details are set outside it:

```bash
export BEANCOUNT_MCP_URL=http://127.0.0.1:8421
export BEANCOUNT_MCP_TOKEN_FILE=~/finance/service/.env      # or export the token itself
S=<repository>/integrations/claude-code/scripts/review.mjs
node "$S" details personal Assets:Barclays:Current bank_name=Barclays sort_code="20 12 34"
node "$S" details personal Assets:Barclays:Current          # show everything, in full
node "$S" details personal Assets:Barclays:Current -iban    # clear a field
```

The token file may hold the bare token or the service's own env file; the script reads `BEANCOUNT_MCP_AUTH_TOKEN=` from it.

## Notes

- The plugin is read from the repository folder, so edits there apply at the next session start or `/reload-plugins`.
- Hooks and commands are shell strings, and Windows runs them through `cmd.exe`: each one here starts with `node "…"`, which `cmd.exe`, PowerShell, Git Bash and a POSIX shell all run. A bare `.sh` script would not run on Windows at all.
- Tool names and schemas are a contract the plugin depends on. See [Development](../development/integrations.md).
