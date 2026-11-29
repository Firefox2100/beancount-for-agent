# Paying off debt

`get_debt_plan` works out how to clear loans and credit cards, month by month. It is a reference calculation from the balances in the ledger and the rates you give it, not an offer and not advice.

## What counts as a debt

Every open account of type `loan` or `credit_card` with a balance owed, together with its sub-accounts (a card's unbilled account counts with the card). The plan covers one currency. Debts in other currencies are named in the notes and left out.

## What the ledger does not know

The ledger holds balances, not terms. For each debt the plan needs two figures and says where each came from:

| Figure | Taken from | If missing |
| --- | --- | --- |
| Annual rate $r$ (percent) | the request, then the account's interest rate in the profile | planned at 0% and listed as an assumption |
| Minimum payment $m$ | the request | $m = \frac{r}{1200}B + 0.01\,B$ for balance $B$: the month's interest plus 1% of the balance |

An agent should ask the user for the real rate and minimum instead of relying on the fallbacks.

## The simulation

Each month, for every debt with balance $B_t$:

1. Interest is added: $B_t \leftarrow B_t + \operatorname{round}\!\left(B_t \cdot \frac{r}{1200}\right)$.
2. Every minimum is paid (or what is left of the balance, if less).
3. What remains of the monthly budget $M$, that is $M - \sum m$, goes to one debt at a time in the order of the strategy, until the budget is used or the debt is cleared.

If the budget is below the sum of the minimums, the minimums are paid anyway and a note says so.

| Strategy | Extra money goes to | Tends to |
| --- | --- | --- |
| `avalanche` | the highest rate first | pay the least interest |
| `snowball` | the smallest balance first | clear whole debts sooner |
| `minimum` | nowhere: only minimums are paid | show the cost of doing nothing more |

```mermaid
flowchart LR
  A[Balances and rates] --> B[Add a month of interest]
  B --> C[Pay every minimum]
  C --> D[Spare budget to the first debt in strategy order]
  D --> E{Anything owed?}
  E -- yes --> B
  E -- no --> F[Debt free date and interest]
```

## The result

For each debt: when it is cleared, how many months it took and the interest it cost. For the whole plan: the debt-free date, total interest, and the interest saved against paying only the minimums, when both are cleared. Yearly checkpoints show what is left. The simulation stops after 50 years and says so if the debts are still not cleared, which usually means the budget does not cover the interest.

## Limits

The plan assumes fixed rates, payments on the first of each month, and no new spending on the cards. Promotional rates, fees, and minimums that change with the balance are not modelled.
