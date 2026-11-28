---
title: What agents get back
---

Three things keep the agent surface small and usable by a model with a limited context.

## Proposals come back as a summary

Every proposal an agent makes returns the usual fields (id, status, note, who made it) and a **summary**: how many entries it holds, the first and last date, the accounts it touches, the money it moves per currency, and its first few entries in one line each. The whole **operation** is included only when the change is small (five entries or fewer). A large one, such as an import of two hundred statement lines, comes back with `operation` empty; `get_proposal` returns it whole when asked (`full`). `list_my_proposals` is summaries throughout.

Every proposal also carries its **provenance**, where it came from, so an agent can explain it and a person sees it in the inbox: a recipe (and which), a statement import (which statement, which lines), a recurring item (and which occurrence), a reconciliation, a setup change, and any receipts attached.

## Searches come a page at a time

`search_transactions` returns `total`, `offset`, `next_offset` and the transactions. Pass `next_offset` as `offset` for the next page. It never returns more than a hundred at once. `get_transaction` finds one by its id, which also appears in checks, open items, import matches and proposals.

## Failures have codes

A failure keeps its readable message and adds a stable `code` and, where it helps, the fix in named fields. On REST they are in the body; over MCP the message leads with the code.

| Code | Meaning | Fields |
| --- | --- | --- |
| `ambiguous_account` | A name fits several accounts | `candidates`, `query` |
| `unknown_account` | A name fits none | `candidates` (the nearest), `query` |
| `unresolved_currency` | An amount needs its currency written | `field`, `currencies` |
| `missing_profile_setting` | A recipe needs something the account's profile does not say | `setting` |
| `import_category_incomplete` | Statement lines still need an account | `lines` |
| `stale_version` | The ledger moved on since the version given | |
| `proposal_conflict` | The entry a proposal targets was changed after it was proposed | |
| `ledger_rejected` | The change would introduce ledger errors | `errors` |
| `user_only` | Only the user can do this | |
| `unsupported_recipe`, `not_found`, `statement_refused`, `receipt_refused`, `invalid_request` | The rest | |

## Registering fewer tools

Forty tools is more than a small model chooses well from. `MCP_TOOL_GROUPS` registers only the groups a deployment wants (`core`, `planning`, `statements`, `receipts`, `setup`). DeepSeek Harness switches its own groups per conversation.
