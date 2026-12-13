# Changelog

All notable changes to this project are written here, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project follows
[semantic versioning](https://semver.org/). What counts as stable is in the documentation under
*Stability and versioning*. Every package of the project (the service image, the DeepSeek Harness plugin on npm, the
Claude Code and Codex plugins) carries the same version number, even when its own code did not change.

## [Unreleased]

### Added

**Web interface**
- The web interface is available in Simplified Chinese as well as English. It follows the browser's language, and a selector in the sidebar (and on the sign-in page) remembers your choice. Ledger content is shown as written. The explanations the services write (check findings, forecast, debt and pattern notes, tax-rule notes and caveats, account type help) are translated here too, while agents and the API still receive them in English.

### Changed

**The DeepSeek Harness plugin**
- The plugin now targets DeepSeek Harness `0.3.0-rc.1` (`>=0.3.0-rc.1 <0.3.1-0`) and no longer installs on the 0.2.2 line. DSH removed the per-step `when` condition for tools, so the plugin now adds the tools each conversation sees itself (through an `AgentToolRegistry`) whenever its tool groups, the service's receipt ability or the conversation change. Its tools declare that they do not depend on the machine a command runs on, so they keep working when a conversation uses a remote execution host.
- Zod is 4.6.6, matching DSH, and the plugin's dock page builds against React 19. Node.js 24.22.3 or newer is required, as DSH itself now requires.

## [1.2.0] - 2026-12-04

### Added

**What agents should know**
- Standing rules for agents, in your own words ("Pay with the Rewards card unless I say otherwise", "Foreign purchases go on the BoC Platinum card"), and other names for accounts (`BoC`, `中国银行`, `白金卡`). Any of those names can be used wherever an account is asked for, and a name belongs to one account only.
- You set them in the web interface (rules on the Accounts page, names on each account's page) or through the API. Agents read them with `get_preferences` (DeepSeek Harness: `finance_preferences` and the overview), see each account's names in `list_accounts`, and propose new ones with `propose_setup` (items `preference` and `aliases`), which you approve in the inbox. The Claude Code briefing and the DeepSeek Harness dock show them too.
- The service's profile format is now version 2. An older service refuses a version-2 profile rather than dropping the new settings when it saves.

**Proposals**
- An entry and the accounts it needs are now one proposal: `record_expense`, `record_income`, `record_transfer` and `perform_recipe` take `open_accounts`, which are opened first, on the day of the entry, in the same atomic change. Agents in Claude Code and Codex no longer have to wait for an account to be approved before proposing the entry that uses it.

### Fixed

**Documentation**
- The generated MCP tool reference now lists `request_approval`, and descriptions containing braces no longer break the documentation build.


**Release process**
- The DeepSeek Harness package now declares its GitHub repository, allowing npm to validate trusted-publishing provenance.
- An npm rejection now fails the npm release job instead of leaving the whole workflow green, and the package build checks the provenance URL before publishing.

## [1.1.0] - 2026-12-03

### Added

**Documentation**
- A Simplified Chinese project README, alongside a substantially expanded English README covering the architecture, Docker deployment, integrations, security and development workflow.
- The quickstart now uses the published Docker images and explains the standard and OCR image variants.

### Changed

**The DeepSeek Harness plugin**
- Compatibility has been verified with DeepSeek Harness `0.2.2-rc.1` through `0.2.2-rc.5`.
- Zod was updated from 4.4.3 to 4.6.6.

### Fixed

**The DeepSeek Harness plugin**
- Breakdown, forecast and debt-plan tools now send the active ledger in the query where the service expects it. They therefore use the selected ledger correctly when the service holds more than one ledger.
- The guard reads the arguments of shell and file tools as paths instead of matching text anywhere in them. A commit message, a note or a question that names the ledger format is no longer refused, while a command or a file tool that opens the path still is. `~`, `$HOME` and `%USERPROFILE%` are resolved before the comparison.
- A folder in `guardPaths` now protects what is inside it and nothing else, so `D:\ledger` no longer refuses `D:\ledger-old`, and the comparison is case-insensitive on a drive-letter path.
- The sidecar folder is refused wherever it appears in a path, not only when it ends one.

## [1.0.0] - 2026-11-30

The first release. Everything below is new.

### Added

**The service**
- A ledger service on Beancount 3: a REST API, an agent API and an MCP endpoint over one service layer. Agents never read or write ledger files; every change is a validated operation.
- **Proposals and approval.** Agent writes are stored as pending proposals showing the exact postings, and only a person approves them: in the web interface, in a harness plugin, or through `request_approval`, which asks the user with an MCP elicitation (a setting turns it off).
- Three ledger file layouts (one file, split by year, split by month), several ledgers per instance, atomic validated writes, concurrent editing with Fava, and a sidecar profile with its own schema version.
- **Account profiles and recipes** for everyday events: checking, savings, cash and wallets, credit cards (including cards that bill in several currencies and share a credit pool), loans, receivables and payables with open-item matching, and brokerage trades. Recipes can be defined as data. Amounts may be formulas that the service works out exactly.
- **Splitting one payment** over several expense accounts, and **one receipt attached to several entries**.
- **Views and analysis:** balances, due dates, credit pools, financial position with approximate reference values, income statements, budgets, goals, recurring items with suggestions, a categorical and sampled **breakdown** ("November of every year", "first week against the last"), a **forecast** with a range, a verdict and "can I afford this", **patterns** (unusual entries, trends, seasonality), **debt payoff plans**, and **holdings** with an annual return.
- **Tax (UK personal tax, reference only):** income by kind from marks you set on accounts, an income tax estimate with the personal allowance taper, savings and dividend rules and ISA allowance use, and capital gains on shares and funds by the same-day, 30-day and section 104 rules. Rates are data with their gov.uk sources; figures not confirmed on an official page are listed. More regimes can be added by pull request.
- **Bank statements:** import OFX, camt.053 and MT940 files, review them against the ledger, and propose what is missing. **Reconciliation** marks confirmed entries cleared and asserts the closing balance.
- **Receipts:** store, link and remove them, and optionally let an agent read them (PDF text and OCR), with the picture shown beside the proposal that used it.
- **Checks** for errors, overdrawn accounts, likely duplicates, unchecked balances and more.
- **A web interface** with an approval inbox, overview, history, accounts, goals, budgets, reports, analytics, forecast, debt, investments, tax, recurring items, receipts, statements and credit pools.
- Bearer-token authentication, an optional OIDC sign-in for MCP (for the Codex integration only, behind TLS), per-connection tool groups, structured error codes and compact proposals.
- A Docker image (`beancount-mcp`, and an `-ocr` variant with receipt reading), configured by environment variables.

**Integrations**
- **DeepSeek Harness** plugin (`dsh-beancount` on npm): native finance tools, a session-held ledger, approval cards, and a dock with overview, planning and approval.
- **Claude Code** plugin: MCP connection, skill, a briefing at session start, a guard for ledger files, a read-only analyst subagent, tool groups, receipt attachment, and user-only commands to review, approve, reject and manage receipts.
- **Codex** plugin: MCP connection with OAuth, the finance skill and a setup check for human approval.
- The three integrations give the model the same guidance, and a test keeps them in step.

**Documentation**
- A documentation site in English and Chinese with the methods written out (forecasting, tax, debt), reference pages generated from the code, and guides for each integration, backup and upgrading, and stability.

### Known limitations
- Tax covers UK personal income tax and capital gains on shares and funds only. The 2025-26 ISA limit and the year of the personal savings allowance are not stated on an official page, so they are flagged in the summary.
- Single user. The service does not provide TLS: run it behind something that does if it leaves your machine.
- Reconciliation needs statements covering the period.
