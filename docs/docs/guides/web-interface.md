---
title: Web interface
---

A small server-rendered interface at `/ui/`. It is where a person does what only a person should (approving proposals, bank details, budgets and goals) and it ships its own opinionated dashboard: your position, what is due, budgets, goals, recurring items, reports and, later, analytics and tax. It is not a ledger editor, and it does not replace [Fava](fava.md), which stays the place to explore and edit the ledger freely.

## Sign in

Open `http://<host>:<port>/ui/` and enter the service token. You get a signed, expiring cookie, so the token is never kept in the browser. With no token configured the interface is open, like the API.

## Inbox

The front page lists what is **waiting for your approval**, per ledger and oldest first. Each card shows who proposed it (`agent/mcp`, `agent/dsh`), when, the agent's note, and the **exact postings**. Add an optional note and press **Approve** or **Reject**.

If approval fails (for example the ledger changed under a proposal that edits an entry) the reason is shown on the page and the proposal stays pending.

Each ledger also links to its **history**: the last fifty resolved proposals with their notes.

## Overview

Each ledger has an **overview**, the same one the DeepSeek Harness dock shows: assets, liabilities and net position over the last twelve weeks or months, the asset allocation, what is due soon, and every account grouped by type with its balance. Valuations are approximate reference values and are never written to the ledger (see [Views](../concepts/views.md)); the **Refresh rates** button throws the rate cache away and prices the ledger again. Long numbers are written with commas, such as `123,456.78`, here and in the dock.

## Receipts

**Receipts** (per ledger) is where you upload a receipt photo or PDF, optionally linking it to a transaction. It lists what is stored and whether the ledger links it, and a stored receipt can be linked to a transaction from there. A proposal an agent makes from a receipt shows it in the inbox beside the postings. See [Receipts](../concepts/receipts.md).

## Goals

**Goals** (per ledger) lists each savings goal with a progress bar, what remains, what to put aside each month to arrive on time and when the plan reaches the target. See [Goals](../concepts/goals.md). The overview also lists **Worth a look**: errors, overdrawn accounts, stale balances and likely duplicates, see [Checks](../concepts/checks.md).

## Budgets

**Budgets** (per ledger) shows each limit with a progress bar and a marker for how far through the period you are, the projection, the daily allowance and the earlier periods. It suggests budgets from your history and has a form to add one. Budgets that are over or ahead also appear on the overview. See [Budgets](../concepts/budgets.md).

## Debt and investments

**Debt** (per ledger) plans how to pay off the loans and cards you owe on: choose a monthly budget and a strategy and it shows when each debt is cleared, the interest, and what that saves against paying only the minimums, with every rate or minimum it had to assume. See [Paying off debt](../concepts/debt.md).

**Investments** shows what is held at cost and at the latest price recorded in the ledger, with the unrealised gain and the annual return. Capital gains on what was sold are on the **Tax** page. See [Tax](../concepts/tax.md).

## Reports

**Reports** (per ledger) shows income and expenses over a period by account, with a month or week breakdown, an optional comparison with the period before, and drill-down into a group. See [Reports](../concepts/reports.md).

## Recurring

**Recurring** (per ledger) lists each schedule with what is overdue or coming up, repeating payments found in your history with an **Add** button, and a form to add one yourself. Items due soon also appear on the overview. See [Recurring items](../concepts/recurring.md).

## Statements

A statement's page also shows its **reconciliation** against the ledger, and the button that marks the confirmed entries cleared. See [Reconciling against a statement](../concepts/reconciliation.md).

**Statements** (per ledger) is where you upload a bank file for an account. It lists what was uploaded, how many lines are still new and any warnings, and each statement opens to its numbered lines with their status. The agent then proposes the new lines for you to approve in the inbox. See [Importing statements](../concepts/imports.md).

## Accounts

The accounts of a ledger, with their type, currencies, bank and the other names you call them by. Above them, **What agents should know** lists your standing rules for agents ("Pay with the Rewards card unless I say otherwise"): add, change or remove them there. See [What agents should know](../concepts/preferences.md).

Click an account for its page, which has three forms:

**Also called.** Other names for the account, separated by commas (`BoC, 中国银行, 白金卡`). An agent takes any of them to mean this account; a name can belong to one account only.


**Bank details.** Sort code, account number, IBAN, SWIFT/BIC, card number and expiry, and so on, shown here in full. Leave a field empty to remove it. Values are validated and normalised. Agents see the sensitive ones masked and cannot set any. See [Accounts](../concepts/accounts.md#bank-details).

**How the service treats it.** The description agents read to recognise the account, statement day and due day, credit pool, interest rate and maturity date, and the default accounts for autopay, unbilled purchases, interest, settlement and gains. Saving checks the profile's revision, so a stale page cannot overwrite a newer one.

## Credit pools

Name a pool, give its limit and currency, and put cards in it from their account pages. Clear a pool's name to remove it. See [Views](../concepts/views.md#credit-pools).

## Language

The interface is available in English and Simplified Chinese. It follows the browser's `Accept-Language`, and the language selector in the sidebar (also on the sign-in page) remembers your choice in a cookie. Only the interface's own text is translated: account names, narrations, your standing rules and other content from the ledger appear as written. The explanations that come from the services (check findings, forecast and debt notes, tax-rule notes) are translated in the interface only: an agent, and the API, always receive them in English.

## Notes

- Every form carries a token tied to your session, and the browser's `Origin` is checked, so a page on another site cannot submit one.
- The interface calls the same services as the API and the agent tools, with no logic of its own.
- Nothing in the agent-facing text mentions it. An agent has no reason to know it exists.
