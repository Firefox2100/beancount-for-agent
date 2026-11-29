---
title: Tax
---

The tax summary adds up a tax year from the ledger and, where the rules are known, estimates the tax. It is **a reference, not advice and not a return**: check the figures with the tax authority or an adviser.

## Regimes

The rules are a selectable regime, chosen per ledger in the web interface (Tax page) or with `PUT /ledgers/{id}/tax/regime`. The default is `uk`: UK personal income tax for England, Wales and Northern Ireland. Only a user chooses the regime. Rates are data, in a file in the repository with the pages they came from and any figure that was not confirmed on an official page. Adding a tax year means adding a section to that file. Adding a regime means a module registered in `beancount_mcp/tax/__init__.py`: regimes are part of this repository, not plugins, so pull requests are welcome.

## Marking accounts

Nothing is counted until an account is marked, because a ledger cannot say by itself whether a gift or a refund is taxable.

| Mark | On | Meaning |
| --- | --- | --- |
| `employment_net` | Income accounts | Pay already received after tax and National Insurance were taken, such as a net salary. It is listed, but **not taxed again** and not part of the estimate, because PAYE has already settled it. Record gross pay and the tax paid (a salary entry with deductions) and mark the gross account `employment` to include it. |
| `employment`, `self_employment`, `interest`, `dividends`, `property`, `pension`, `other` | Income accounts | Taxable income of that kind. |
| `exempt` | Income accounts | Not taxable (interest inside an ISA, a gift, a refund). |
| `tax_paid` | Expenses accounts | Tax already paid or withheld, such as PAYE. |
| `tax_advantaged_savings` | Assets accounts | A tax-free wrapper (an ISA). Money paid in from outside counts towards its annual limit. |

A mark covers the accounts under it. The marks live in the service's profile, not in the ledger. A user sets them on the Tax page or through the API; an agent proposes them (`propose_setup` with item `tax_mark`, the id being the account name) and a person approves. Income accounts without a mark are listed in the summary with a guess from their name, and are not counted.

Record income **before** tax and the tax withheld as a separate expense account marked `tax_paid`. If only the net pay is recorded the estimate will be too low.

## The summary

`get_tax_summary` (REST `GET /ledgers/{id}/tax/summary?year=2026-27`) gives, for one tax year:

- income by kind, with the accounts behind each;
- tax already paid, and for the UK regime an estimate: personal allowance (reduced above the taper threshold), the starting rate for savings, the personal savings allowance by tax band, the dividend allowance, and savings and dividends stacked on top of other income;
- allowance use: ISA subscriptions against the annual limit, dividend and savings allowances;
- notes, the sources of the rates, and anything not confirmed.

Income in other currencies is listed but not converted or counted. The UK estimate leaves out National Insurance, Scottish rates, gift aid, pension relief, the marriage allowance, benefits in kind and capital gains. Capital gains (shares, funds) are not built yet; the regime interface leaves room for them.

## How the UK tax is calculated

This section is the method of the `uk` regime, for England, Wales and Northern Ireland. It is a simplified reference calculation: it follows the order of the rules but leaves out the reliefs listed at the end. The rates and thresholds are not in the code: they are in `src/beancount_mcp/tax/uk_rates.toml`, one section per tax year, each with the pages they were read from and a list of anything that could not be confirmed. The tables below show the 2026-27 section; the file is the source of truth.

```mermaid
flowchart TD
  A[Entries in the tax year 6 April to 5 April] --> B[Marked accounts]
  B --> C[Income by kind]
  C --> N[Non-savings: employment, self-employment, property, pension, other]
  C --> S[Savings interest]
  C --> D[Dividends]
  N --> E[Personal allowance, reduced above 100,000]
  S --> E
  D --> E
  E --> F[Taxable non-savings]
  E --> G[Taxable savings]
  E --> H[Taxable dividends]
  F --> I[Stack on the bands]
  G --> J[Starting rate and savings allowance, then stack]
  H --> K[Dividend allowance, then stack]
  I --> L[Estimated tax]
  J --> L
  K --> L
  L --> M[Less tax already paid: tax due or possible refund]
```

### Which income goes where

Each marked income account is added up in pounds sterling over the tax year, from 6 April to 5 April. The kinds fall into three groups, because the rules tax them in this order and at different rates:

- $N$, **non-savings** income: employment, self-employment, property, pensions and other.
- $S$, **savings** income: interest.
- $D$, **dividends**.

Accounts marked `exempt` are left out, and money paid into an ISA-type account is tracked separately as a subscription (below). Tax withheld at source (`tax_paid`) is added up and set against the result at the end.

### Personal allowance

Total income is $I = N + S + D$. The personal allowance $A_0$ is reduced by £1 for every £2 of income above £100,000:

$$
A = \max\left(0,\ A_0 - \tfrac{1}{2}\max\left(0,\ I - 100000\right)\right)
$$

With $A_0 = 12{,}570$ it reaches zero at £125,140. The allowance is used against non-savings income first, then savings, then dividends. What is left of each, after the allowance, is the **taxable** amount, written $N_t$, $S_t$ and $D_t$.

### Bands

The bands are measured on taxable income, in the order non-savings, then savings, then dividends:

| Band | Taxable income | Non-savings and savings | Dividends |
| --- | --- | --- | --- |
| Basic | up to 37,700 | 20% | 10.75% |
| Higher | 37,700 to 125,140 | 40% | 35.75% |
| Additional | over 125,140 | 45% | 39.35% |

A slice of income that sits across a boundary is split, and each part is taxed at its own rate. Savings and dividends sit **on top of** the income below them, which is why a pound of interest costs more tax for someone who already earns a lot.

### Savings allowances

Two allowances make part of the savings income tax-free. They are taken from the **lowest** part of the savings, and that part still fills up its band.

- **Starting rate for savings:** a 0% band of £5,000, reduced pound for pound by non-savings taxable income, so it is only available when $N_t$ is small:

$$
B_{\text{start}} = \max\left(0,\ 5000 - N_t\right), \qquad F_{\text{start}} = \min\left(S_t,\ B_{\text{start}}\right)
$$

- **Personal savings allowance:** £1,000, £500 or £0, depending on whether total taxable income, $N_t + S_t + D_t$, ends in the basic, higher or additional band:

$$
F_{\text{psa}} = \min\left(S_t - F_{\text{start}},\ \mathrm{PSA}\right)
$$

The savings that are taxed are the rest, stacked on $N_t$ and charged at the savings rate of the band they fall in.

### Dividend allowance

The first £500 of taxable dividends are charged at 0%, but still use up band space. The rest is stacked on $N_t + S_t$ and charged at the dividend rate of the band it falls in.

### Total and balance

$$
\text{tax} = \sum_{\text{slices}} \text{slice} \times \text{rate}, \qquad \text{balance} = \text{tax} - \text{tax already paid}
$$

where the slices are those of non-savings, savings and dividends in each band, after the allowances above. A positive balance is still to pay and a negative one is a possible refund.

### ISA subscriptions

Money paid **into** a `tax_advantaged_savings` account from outside counts as a subscription. In a transaction, the amount that went in is limited by the amount that left other asset or liability accounts, so interest credited to the account and moves between ISAs are not subscriptions. The total is shown against the annual limit (£20,000 for 2026-27). When a tax year's limit has not been confirmed, no limit is shown.

### Worked examples (2026-27)

| Income | Working | Tax |
| --- | --- | --- |
| Employment £30,000 | $(30000 - 12570) \times 20\%$ | £3,486.00 |
| Employment £30,000 and interest £1,500 | £3,486 plus $(1500 - 1000) \times 20\%$ | £3,586.00 |
| Employment £30,000 and dividends £2,000 | £3,486 plus $(2000 - 500) \times 10.75\%$ | £3,647.25 |
| Employment £60,000 | $37700 \times 20\% + (47430 - 37700) \times 40\%$ | £11,432.00 |
| Employment £14,000 and interest £4,000 | £286 on pay; the 0% band (3,570) and the allowance (430) cover all the interest | £286.00 |
| Employment £110,000 | allowance $12570 - 5000 = 7570$, then $37700 \times 20\% + 64730 \times 40\%$ | £33,432.00 |

These are also cases the regime's tests check by hand.

### What it leaves out

The estimate does not include National Insurance, the Scottish rates, gift aid, pension contributions and relief, the marriage allowance, benefits in kind, losses, or capital gains. Income in other currencies is not converted. Where the ledger records pay after tax was taken, the estimate understates the tax: record pay before tax and the tax withheld as an expense marked `tax_paid`.

### Adding a tax year or a regime

## Capital gains

Sales of shares and funds in the tax year are listed in the summary with their gain, matched to a cost by the UK rules for individuals, in this order:

1. **Same day.** A sale is matched with units bought on the same day.
2. **Next 30 days.** Units bought in the 30 days *after* the sale are matched next, earliest first ("bed and breakfasting").
3. **Section 104 pool.** The rest is matched with the pool of everything else bought earlier, at its average cost: $\bar c = \frac{\text{total cost of pool}}{\text{units in pool}}$. A sale of $n$ units costs $n \bar c$ and takes $n$ units and $n \bar c$ out of the pool.

For each match, $\text{gain} = \text{units} \times (\text{sale price} - \text{cost per unit})$. Gains and losses in the year are netted, then:

$$\text{taxable} = \max(0,\ \text{net gain} - \text{annual exempt amount})$$

The taxable gain is taxed at the lower rate (18% in 2026-27) only as far as it fits in what is left of the basic rate band after income, and the rest at the higher rate (24%). The exempt amount (£3,000) and rates are in `uk_rates.toml` with their gov.uk sources, and a year with no figures on file lists the gains but estimates no tax.

Accounts marked as a tax-free wrapper (an ISA) are left out. Not modelled: dealing costs and fees, losses carried forward from earlier years, residential property and other assets, and the rules for foreign or reorganised shares. A sale with no recorded price is not counted, and a sale of units the ledger never shows being bought is reported and left out.

## Holdings and returns

`get_holdings` lists each commodity held at cost in `Assets` accounts, its value at the latest `price` directive, and the unrealised gain. The **annual return** is the money-weighted rate (XIRR): the rate $r$ for which

$$\sum_i \frac{F_i}{(1 + r)^{d_i / 365}} = 0$$

where $F_i$ are the purchases (negative), sales (positive) and today's value (positive), and $d_i$ is the days since the first. It is solved by bisection, so there is no extra dependency. Dividends and fees are not included, and a currency with no purchase, no later value or no price gets no return.

For a new tax year, add a section to `uk_rates.toml` with its figures, the pages they came from, and an `unverified` list for anything not confirmed; nothing else needs to change. For another country, write a module with a `Regime` (it says its tax years, and turns entries and marks into a `TaxSummary`) and register it in `beancount_mcp/tax/__init__.py`, with its method documented here.
