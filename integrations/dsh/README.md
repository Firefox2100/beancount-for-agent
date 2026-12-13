# Beancount for DeepSeek Harness

Manage Beancount ledgers from DSH through a running beancount-mcp service. The plugin is native: its tools call the
service's `/agent/*` HTTP surface directly, with no MCP server to configure.

- **Tools** (`finance_*`): read accounts, balances and transactions; record expenses, income and transfers; run
  account-specific actions (card statements, loans, bills, trades); open and close accounts; amend or delete an entry.
  Every write is a proposal. No tool of the model can approve one: `finance_review` offers it as a card in the
  conversation and records the choice you make there.
- **Session ledger**: the conversation works on one ledger, held in the session. The model switches it with
  `finance_use_ledger`; you switch it in the page or with `/finance ledger <id>`. Tools never show a ledger argument.
- **Tool groups**: `record` (on by default) and `analysis` (off until you turn it on) can be switched per session, in
  the page or with `/finance tools <group> <on|off>`; the tools an agent may call change at its next step, with no
  message added to the conversation.
- **Guard**: shell and file tools are refused when they reach a ledger file, the sidecar folder, DSH's credential store
  or the service's environment. The arguments are read as paths, not as words: a commit message or a note that names the
  file format goes through, a quoted path does not. Folders added to `guardPaths` are protected as paths — what is
  inside them, not everything that starts with the same letters.
- **Skill** (`finance`): how the books are modelled, for models that do not know Beancount.
- **Page** (right dock): overview of the active ledger, and approving or rejecting everything still pending, including
  what other sessions proposed. These calls are made by the host as you, with the stored token, and never appear in the
  conversation.
- **Approval card**: `finance_review` puts one pending proposal in the conversation as a card, with its exact postings,
  and records your answer. It uses DSH's own question card, so it needs no permission of its own and adds no UI to the
  plugin; the model waits for your choice and cannot answer for you.
- **Languages**: the page and the settings tab are translated into every language the harness ships (English, Chinese,
  Japanese, Spanish, French, German, Russian and Portuguese); `locale/*.json` gives each language the plugin's listing text.

## Settings

| Setting | Default | Meaning |
|---|---|---|
| `baseUrl` | `http://127.0.0.1:8421` | Where the service listens. |
| `tokenRef` | `BEANCOUNT_MCP_AUTH_TOKEN` | Name of the credential holding the service token. The value lives in DSH's credential store, never in the profile. |
| `approvalTokenRef` | `BEANCOUNT_MCP_APPROVAL_TOKEN` | Name of the credential holding the approval token. Only needed when the service was started with `BEANCOUNT_MCP_APPROVAL_TOKEN`: the page's approve calls then carry it, because they speak as you. |
| `timeoutMs` | `15000` | Per request. |
| `guard` | `true` | Refuse tool calls that reach the ledger or the credentials. |
| `guardPaths` | none | Folders to protect: everything inside them is refused, and nothing that merely shares their name. |

## Compatibility

DSH is a public beta that breaks between patch releases. `scripts/dsh-compat.mjs` lists the tested releases and the
accepted range; run `pnpm sync:dsh` after editing it. A range says what the package installs on, not what it was tested on.

The `@deepseek-ai/*` packages this plugin builds against pin `zod` to an exact version, so the plugin's own `zod` must
stay on that version too: a second zod instance in one type graph is not structurally compatible, and a bump then makes
`tsc` fail while nothing changes at run time. `pnpm --filter dsh-beancount typecheck` catches it.

## Development

`pnpm test` runs the unit tests against a stub service. `scripts/dev.sh start` runs a `beancount-dev` profile (in its own DSH home, `~/workspace/dsh-dev-home` unless `DSH_HOME` says otherwise) on port
38092; point its `beancount` entry at a throwaway service, never at real ledgers.
