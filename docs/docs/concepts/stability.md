---
title: Stability and versioning
---

The service follows [semantic versioning](https://semver.org/). The image is tagged with its version, and each plugin is released with a version of its own.

## What stays the same within a major version

These are the contracts that integrations and your own data depend on. Within a major version they only grow: new optional fields, new tools and new endpoints appear, and nothing is removed, renamed or given a different meaning.

- **Your data.** Ledger files stay valid Beancount. The metadata keys the service writes keep their meaning, and the sidecar profile is migrated forward by the service. A ledger's layout never changes.
- **The REST API** under `/ledgers`, with its error `code` values, and the agent API under `/agent`. The OpenAPI file in `integrations/contract/` is the description, and a test fails when it is out of date.
- **The MCP tools.** Their names, their argument names and meanings, and what a result contains, as listed in the [tool reference](../reference/mcp-tools.md). The three tool kinds stay as they are: reads change nothing, writes are proposals, and there is no general approve or reject tool.
- **The approval boundary.** An agent never writes to a ledger without a person approving the exact entries.
- **Configuration.** Existing `BEANCOUNT_MCP_` settings keep their meaning and defaults.

## What may change in a minor version

These are stable enough to use, but their details are still being learnt, so a minor version may change them and will say so in the release notes:

- **Calculated figures.** Forecasts, patterns, debt plans and returns are produced by named methods. Methods may be added or improved. A method's name keeps meaning the same calculation; a better one gets a new name or is chosen by `auto`.
- **Tax.** The regimes and their rates are data, updated as tax years are published. Output is a reference estimate, not advice, and says which figures were not confirmed on an official page.
- **Capital gains and holdings.** Shares and funds are supported for the UK rules described in [Tax](tax.md) and may grow.
- **The web interface.** Pages, layout and wording are for people, not programs.
- **Receipt reading.** The OCR engines and the shape of a reading may improve.

## Experimental

Marked so in their own pages, and free to change in any release:

- **`request_approval` with MCP elicitation, and the OIDC sign-in for MCP** (both used by the Codex integration). Turn them off with `BEANCOUNT_MCP_MCP_REQUEST_APPROVAL=false` and `BEANCOUNT_MCP_OIDC_ENABLED=false` (the default).
- **The DeepSeek Harness plugin**, which follows a harness that is itself in public beta and breaks between its patch releases.

## Deprecation

Something stable is first marked deprecated in a minor version, with a note in the release notes and in the relevant reference page, and is removed no earlier than the next major version. A security fix may change behaviour at once and says so.
