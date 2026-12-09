---
title: Proposals and approval
---

Agent changes are not applied directly. They become **proposals** that you review. This is the central safety property of the project.

## The flow

```text
agent ── proposes ──▶ validated by a dry run ──▶ stored as pending
                                                        │
              you review the exact postings ◀───────────┘
                    │                 │
                 approve            reject
                    │
        validated again, then committed
```

1. The agent submits an operation (or a recipe action) with the ledger version it last saw.
2. The service **fully validates it by a dry run** and refuses it if it is invalid. Every stored proposal was valid when it was made.
3. It is stored in `.sidecar/changes/` as `pending`. Nothing has touched the ledger.
4. You review it, with the exact postings and who proposed it, and approve or reject.
5. Approving **re-validates against the current ledger**, then commits. Independent proposals do not invalidate each other, so one approval does not stale the rest.

**An entry and the accounts it needs** are one proposal. When an expense goes to a category that does not exist yet, or a payment comes from a card not yet in the books, the agent names the new account in `open_accounts` on the same call. The service opens it first, on the day of the entry, and validates and applies the whole change atomically, so you approve both at once and never one without the other. An account that is already open, listed twice, or dated after the entry is refused with the reason.

A proposal that targets an existing transaction or record (an amendment or a deletion) fails approval with `409` if that entry was modified after the proposal was made, and stays pending.

A resolved proposal is kept as history. The agent can **withdraw** its own pending proposals, and can list the ones it made. Proposals are private to the client that made them, so two sessions do not see each other's drafts.

## Who can approve

Not the agent. The `/agent` REST surface has no approve or reject operation. MCP exposes no general approval operation; `request_approval` can resolve only its caller's stored proposal after an elicitation-capable client returns the user's explicit approval. The prompt and exact operation come from the service, not from the model. Approval is available through:

- the [web interface](../guides/web-interface.md) (`/ui/`),
- a harness plugin: the [DeepSeek Harness dock page](../guides/deepseek-harness.md) or the [Claude Code review commands](../guides/claude-code.md),
- MCP elicitation in clients that present it as a user-only decision,
- the REST API, `POST /ledgers/{id}/changes/{change_id}/approve` and `/reject`, with a JSON body.

An agent that works only through its tools has no reason to know these exist, and the plugins keep the token out of its reach. See [Security](security.md).

## If the service stops mid-approval

Approving writes the ledger and then the record, so a crash in between could have shown a proposal as still pending after it was already posted. The intent is therefore recorded first: the change is marked `applying` with the ledger version it was approved against before anything is written. If the process stops, the next read of that change settles it — approved, with the version the ledger now has, and a note that the approval was interrupted — instead of applying it twice. Retrying an approval that already went through answers `409`.

## Callers

Requests identify themselves with `X-Actor` (`user` or `agent`, **`agent` when the header is missing**), `X-Client-Id` and `X-Session-Id`. These are for identification and for keeping drafts apart, not authentication. The bearer token is what authenticates, and it proves only that the caller may use the service.

Two decisions are a person's alone, whatever the headers say: a proposal is approved and rejected only by `X-Actor: user`. The check sits in the service, so the web interface, the REST API and MCP all go through it; MCP's `request_approval` passes an `elicited` flag set only after the client returned the user's explicit answer to the exact operation. A program may revise or withdraw only what the same client proposed.

Because `X-Actor` travels with the request, run the service somewhere only you can reach. When other people or untrusted programs share the network, set `BEANCOUNT_MCP_APPROVAL_TOKEN`: from then on `X-Actor: user` is accepted only if the request also carries that token in `X-Approval-Token`. Without it the bearer token alone is enough to speak as the person.

The agent surfaces ignore `X-Actor` and always act as an agent, so they can only propose.

## Direct writes

The ordinary CRUD endpoints commit at once. With `agent_approval_required` true, the default, they refuse `X-Actor: agent` with `403`. A harness plugin whose user approved inside the harness may call them as `user`.

## Auto-approval

With `AGENT_APPROVAL_REQUIRED=false`, an agent's submission is applied at once and recorded as approved. It is validated all the same. Use it only for a ledger you are happy to let an agent write unreviewed.

## Amending and deleting

An agent can propose `amend_transaction` (date, payee, narration, tags; the postings are kept) and `delete_transaction`. To change an amount or an account, the agent deletes the entry and records it again. Both are proposals like everything else.
