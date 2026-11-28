---
title: Reconciling against a statement
---

You can record things as they happen and check them against the bank's statement later. Reconciliation is that check: it holds a statement up against the ledger for one account and says what agrees, what does not, and whether the difference is fully explained. Nothing about the entries themselves changes.

## The statement

A statement comes from either of two places:

- **A file you upload** (OFX, camt.053 or MT940): see [Importing statements](imports.md).
- **A PDF or photo you give an agent.** The agent reads the lines and submits them (`submit_statement`), with the document stored beside them. Money in is positive, money out negative, and when the document shows both balances the **lines must add up from the opening balance to the closing one**. If they do not, the statement is refused and the agent reads the document again. That check is what catches a misread line or sign. The web page shows the document next to the lines, marked as read by an agent, so you can check them.

## What it shows

For the statement's period, the reconciliation lists:

- **Confirmed.** Ledger entries a statement line matches, by the bank's own id or, failing that, by the same amount within two days. Matches by amount and date alone are flagged: look at them before clearing.
- **On the statement, not in the ledger.** Lines you did not record. Record them (`propose_import`).
- **In the ledger, not on the statement.** Entries in the period that the statement does not show and an earlier statement did not clear: still pending at the bank, dated differently, or wrong. This is what you check by hand.
- **The balances.** The statement's opening and closing, the ledger's before the period and at its end, and **what is not explained**: the closing balance less the ledger's, corrected for the two lists above. Zero means every difference is accounted for.

## Completing it

Completing marks the confirmed entries **cleared**: each gets a `cleared` note holding the statement's end date, and nothing else about it changes, so Fava and every other tool read the ledger exactly as before. Entries stay `*`; a `!` flag is not used.

When there is nothing in either list and the balances agree, it can also **assert the closing balance** (a Beancount balance assertion the day after the statement ends). From then on a forgotten or wrong entry dated inside that period is refused, because it would break the assertion. That is the point of it.

You complete it on the statement's page in the web interface, or through `POST /ledgers/{id}/imports/{id}/reconciliation/complete`. An agent **proposes** it (`propose_reconciliation`) and you approve; the inbox says how many entries it marks and whether it asserts a balance. An entry another statement already cleared is not matched again by a later one, and a cleared entry counts as a recent check against the bank in [checks](checks.md).

The agent is told never to clear entries to make the numbers agree.
