---
title: Security model
---

The service holds your financial data and lets software act on it, so the boundaries are explicit.

## What an agent can and cannot do

| An agent can | An agent cannot |
| --- | --- |
| Read accounts, balances and transactions. | Read or write the ledger files, directly or through the service. No tool or endpoint exposes raw file access. |
| Propose changes and ask a capable MCP client to elicit its user's decision. | Choose the approval answer, reject a proposal, or amend one. |
| Withdraw its own pending proposals. | See other clients' drafts. |
| See masked bank details. | Set bank details, change the profile or credit pools, or read a full account number. |
| Create a ledger. | Change the layout of a ledger. |

## The approval boundary is structural

There is no second credential for approval. The `/agent` API has no approve or reject operation, and MCP has no general resolution operation. Its `request_approval` tool can resolve only the exact stored proposal it displays through MCP elicitation, and only after the client returns an explicit true answer. The server generates the question and operation; decline, cancel, unsupported elicitation and stale proposals fail closed.

This boundary trusts the MCP client to put elicitation in front of a person. Deployments that do not trust that client should set `BEANCOUNT_MCP_MCP_REQUEST_APPROVAL=false` (which removes the tool) and approve in or use the web interface, a harness plugin, or the REST API instead. The pending list, full proposal view and decision history keep the elicited decision visible before and after resolution.

## The token

One shared bearer token, `BEANCOUNT_MCP_AUTH_TOKEN`, guards the whole service: the REST API, the agent API and the mounted MCP app. It is checked by middleware at the edge, so services never see it. It proves that the caller may use the service. It does not say who the caller is: `X-Actor` is an identification header, and a request that names no actor is treated as a program, so an ordinary `curl` cannot approve anything.

Because the header travels with the request, the bearer token alone lets anyone who holds it speak as the person. Where that matters, set `BEANCOUNT_MCP_APPROVAL_TOKEN`: `X-Actor: user` is then accepted only together with that token in `X-Approval-Token`, so a harness that holds only the bearer token cannot claim to be you. The two decisions a person owns — approving and rejecting a proposal — are additionally gated in the service rather than in a router, and an agent may revise or withdraw only the proposals the same client submitted.

The token must stay out of the agent's reach:

- Plugins give it to the MCP connection and to their own approval calls, and never put it in the agent's shell environment or files.
- The Claude Code plugin stores it as a sensitive plugin option. The DeepSeek Harness plugin keeps it in DSH's credential store, where the host resolves it for each call and never returns it.
- A blank token means no authentication. Use that only on a loopback you trust.

The web interface signs in with the same token and then uses a signed, expiring, `HttpOnly`, `SameSite=Strict` cookie scoped to `/ui`. The token itself is never kept in the browser.

## Guards in the plugins

The plugins add a second line of defence, because an agent harness usually also gives the agent a shell and file tools:

- The **Claude Code** guard hook refuses file and shell tool calls that touch ledger files, the sidecar, the token or the service settings.
- The **DeepSeek Harness** plugin refuses shell and file tool calls that reach a ledger file, the sidecar folder, DSH's credential store, the service environment, or a folder you configure. Its arguments are read as paths rather than as text, so naming the file format in a message is allowed while opening the path is not, and a configured folder covers what is inside it and nothing that merely starts with the same letters.

These are blunt checks. A false refusal costs a retry; a miss would cost the boundary, so they err towards refusing. The DeepSeek Harness guard narrows that only where a name is clearly prose: inside quotes, in an argument that is a message, or in a path that is not the protected one.

## Masking and what is never stored

Sensitive bank details reach agents only as a mask. Fields that authorise a payment (CVV, PIN, passwords) are not accepted anywhere, and the agent skills tell the model never to ask for them or to repeat numbers a user pastes.

## Validation protects the books, too

Every write is validated on a staged copy and refused if it introduces an error. A confused or malicious proposal cannot leave the ledger in a state Beancount rejects, and cannot be approved if the ledger moved on in a way that conflicts.

## Approving inside a harness

A harness plugin may let you approve without leaving the conversation. The DeepSeek Harness card does it with the question and both buttons **fixed by the plugin**: the model that proposed a change can pick the language and add a remark that is shown as its own, but cannot word the prompt or the choices. A card whose wording the proposer controls could be made to mislead, which would put approval back in the agent's hands.

Codex can use the equivalent MCP elicitation path. Configure its elicitation prompts to surface and keep the approval reviewer set to the user. An automated reviewer is not a human approval boundary.

## Outbound requests

The service makes no outbound request by default. With reference rates switched on (`BEANCOUNT_MCP_REFERENCE_RATES_ENABLED`) it asks a rate provider for exchange rates. The request names currency codes and dates only. See [Views](views.md#reference-values).

## What is out of scope

- The service does not provide TLS. Put it behind something that does if it leaves the machine.
- There is one user. Per-user permissions are not modelled.
- A local model or a hosted one sees whatever the tools return. Masking limits that, and the choice of model is yours.
