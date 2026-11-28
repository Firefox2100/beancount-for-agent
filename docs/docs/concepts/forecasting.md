---
title: Forecasting
---

The forecast answers *what will my balance be*, *will I be short before payday* and *can I afford this*. It is **a projection from your own past records, not a promise**. Everything is deterministic: the same ledger and the same question give the same answer, and the result always says which method it used and how much history it had.

`get_forecast` (REST: `POST /ledgers/{id}/analytics/forecast`) returns the expected balance of your cash accounts as a range, the lowest balance reached, the chance of dipping below a buffer you choose and, if you give it a payment to test, a verdict. The web interface has a Forecast page that draws the same range.

## The idea

Money that is **planned** is calculated: a salary or rent has a date and an amount. Money that is **ordinary** (groceries, fares, treats) is unknown, so it is estimated from the past and simulated many times. Keeping the two apart is how cash-flow forecasts are usually built, and it keeps the part you can know exact.

```mermaid
flowchart LR
  A[Ledger] --> B[Cash accounts and balance now]
  A --> C[Recurring items]
  A --> D[Past months of ordinary spending]
  C -->|placed on their dates| G[Planned flows]
  D --> E{Method}
  E -->|median, EWMA, seasonal, budget, run rate| F[Expected spending per day]
  D -->|past days| H[Pool of daily amounts]
  F --> I[Simulate many futures]
  H --> I
  G --> I
  B --> I
  I --> J[Range, lowest balance, chance below buffer]
```

## What counts as cash

By default the cash accounts are the open `Assets` accounts of type `checking`, `savings`, `cash` or `ewallet` (and accounts with no type). Name accounts with `accounts` to choose others. One currency is forecast at a time, by default the one the accounts hold most of. Credit cards are not accounts of the forecast: a card purchase leaves your cash when you **pay the card**, and that payment is part of ordinary spending, so nothing is counted twice. Investments are left out.

## Step 1: planned items

Each recurring item with exactly one side in the chosen accounts becomes dated flows: money leaving (rent) is negative, money arriving (salary) is positive. Occurrences already recorded are skipped, and one that is overdue and unrecorded is expected tomorrow. An item in another currency is left out and mentioned in the notes.

## Step 2: ordinary spending in the past

The history is every movement of the cash accounts that is **not** planned, not a transfer between the chosen accounts, and not dated in the future. For each whole calendar month $t$ it gives a total spent $x_t$ (money leaving) and a total received. The first month of the ledger and the current month are left out because they are partial. Up to the last 36 months are used.

## Step 3: expected spending by method

Let $x_1, \dots, x_n$ be the monthly totals, oldest first. The method turns them into an expected monthly figure $\hat{M}$, and a daily figure

$$
\hat{d} = \frac{\hat{M}}{30.4375}
$$

where $30.4375 = 365.25 / 12$ is the average month. The methods are:

| Method | Expected month $\hat{M}$ | When it is used |
| --- | --- | --- |
| `median` | the median of the last 12 months | the default for short histories; robust to one odd month |
| `ewma` | exponentially weighted average, below | when recent months are more telling |
| `seasonal` | a level times a calendar-month index, below | 24 or more whole months |
| `budget` | the sum of your budgets in this currency, per month | no whole month yet, but budgets exist |
| `run_rate` | spending so far divided by days so far, times a month | a ledger younger than a month but at least 14 days old |

**Exponentially weighted average.** Starting from $s_1 = x_1$, each later month updates a level with $\alpha = 0.5$:

$$
s_t = \alpha\, x_t + (1 - \alpha)\, s_{t-1}, \qquad \hat{M} = s_n
$$

so the latest month counts for half, the one before for a quarter, and so on.

**Seasonal.** Spending that depends on the time of year (heating, holidays, Christmas) is found by comparing each month with the average of the twelve months around it. The centred 12-month average is

$$
\mathrm{CMA}_t = \frac{1}{12}\left(\tfrac{1}{2}x_{t-6} + \sum_{i=-5}^{5} x_{t+i} + \tfrac{1}{2}x_{t+6}\right)
$$

and each month's ratio is $r_t = x_t / \mathrm{CMA}_t$. The index $s_m$ of a calendar month $m$ is the average of its ratios, scaled so the twelve indices average 1. The expected spending in that month is the recent level (the mean of the last 12 months, $\bar{x}_{12}$) times its index, spread over the days of the month:

$$
\hat{M}_m = \bar{x}_{12}\, s_m, \qquad \hat{d} = \frac{\hat{M}_m}{\text{days in the month}}
$$

At least 24 months are needed so that every calendar month appears once. Before that this method is refused rather than guessed.

**Budget.** A weekly budget counts as $52/12$ months of its limit, a yearly one as $1/12$.

**Run rate.** With no whole month of history, $\hat{d}$ is simply the total spent so far divided by the number of days since the first entry. It is marked low confidence.

### Choosing the method: `auto`

With at least three whole months, each candidate is tested on months it had not seen. For each of the last $k$ months (at most six, each with at least three months before it) the method predicts the month from the earlier ones, and its average miss is

$$
\mathrm{MAE} = \frac{1}{k}\sum_{j=1}^{k}\left|\hat{x}_j - x_j\right|
$$

The lowest wins, and a tie goes to the median. `seasonal` joins the test only with 26 or more months. The scores are returned with the forecast, so you can see how well each method does on your own data. With one or two whole months the median is used. With none, `run_rate` is used from 14 days of entries, then `budget` if budgets exist; with fewer than 14 days and no budgets the forecast refuses, because a few days of rent or one large purchase would be mistaken for a habit. Every one of those cases is marked low confidence.

## Step 4: simulating futures

Ordinary spending is not the same every day, so the forecast does not stop at $\hat{d}$. It keeps a **pool** $P$ of the money spent on each past day (up to the last 12 whole months, including days with nothing spent). For each of $N$ simulated futures (1000 by default) and each coming day $d$ it draws a past day $y_{i,d}$ from the pool at random and scales it so the average matches the method:

$$
c_d = \frac{\hat{d}_d}{\bar{P}}, \qquad \text{spent on day } d = c_d\, y_{i,d}
$$

The balance of future $i$ at the end of day $t$ is

$$
B_{i,t} = B_0 + \sum_{d \le t}\left(p_d + g\right) - \sum_{d \le t} c_d\, y_{i,d}
$$

where $B_0$ is today's balance, $p_d$ the planned flows on day $d$ (negative for payments), and $g$ the expected unplanned income per day, which is zero unless you ask for it with `include_irregular_income`, because assuming income you were not promised is the less cautious error.

The random numbers come from a fixed seed, so the answer does not change between runs, and a payment you test is judged against the same simulated futures as the base case.

## Step 5: reading the result

At every checkpoint (weekly, and the last day) the forecast reports three quantiles of $B_{i,t}$ across the futures, by linear interpolation between ranks:

- **low**: 1 future in 10 ends below it,
- **middle**: half end below it,
- **high**: 9 in 10 end below it.

It also reports the balance with planned items only (`committed_only`), so you can see what the range adds. The **lowest balance** of each future is $L_i = \min(B_0, \min_t B_{i,t})$, and the forecast gives its quantiles, the day the middle path is at its lowest, and the chance of dipping below the buffer $b$:

$$
\Pr(\text{below buffer}) = \frac{\left|\{\, i : L_i < b \,\}\right|}{N}
$$

### Can I afford this?

A test payment is added to the planned flows on its date, and the lowest balance is recomputed on the same futures. The verdict follows the 10th and 50th percentile of the lowest balance, with $b$ the buffer:

| Verdict | Condition | Meaning |
| --- | --- | --- |
| `yes` | $L^{10\%} \ge b$ | even in a bad case (1 in 10) you stay above the buffer |
| `tight` | $L^{50\%} \ge b > L^{10\%}$ | a typical future is fine, but a bad one is not |
| `no` | $L^{50\%} < b$ | a typical future dips below it |

### Goals

For each goal with a deadline in the forecast's currency, the expected surplus per month is the middle path's change over the horizon $H$ (in days):

$$
\text{surplus} = \frac{B^{50\%}_H - B_0}{H / 30.4375}
$$

and the goal is `affordable` when the surplus covers the monthly amount the goal needs. It is only checked for horizons of 30 days or more, and it does not subtract the saving from the balance.

## Worked example

Five whole months of ordinary spending were 210, 250, 230, 300 and 240.

- Median: the middle value, 240, so $\hat{d} = 240 / 30.4375 \approx 7.88$ a day.
- EWMA: $s_1 = 210$, $s_2 = 230$, $s_3 = 230$, $s_4 = 265$, $s_5 = 252.5$, so $\hat{M} = 252.5$.

Suppose the balance is 1,800, rent of 800 is due in 10 days and pay of 2,000 in 20. Over 30 days the planned items add $-800 + 2000 = 1200$, and ordinary spending takes about $240$. The middle of the range ends near $1800 + 1200 - 240 = 2760$, and the low and high ends spread around it by how much your own days vary. Testing a 2,500 purchase on day 5 lowers the lowest balance on every path by 2,500 from then on, and the verdict compares the 10th percentile of that lowest balance with your buffer.

## What this does not know

- Days are drawn independently, so a run of several expensive days (a holiday) is rarer in the simulation than in life.
- It uses cash only. A card purchase appears when the card is paid, and money held in investments is not counted.
- It does not know about inflation, a pay rise, or a one-off you have not recorded. Add those as recurring items or test them as payments.
- With little history the range is a rough guide, and the forecast says so (`confidence: low`).

## Patterns

`get_patterns` (REST: `GET /ledgers/{id}/analytics/patterns?kind=`) looks for what is unusual, changing or seasonal in spending, by expense group (two name segments by default). Each finding names the entries or figures behind it, and the tool says plainly when there is too little history.

**Anomalies.** For a group with at least 8 entries, an entry is unusually large when its robust z-score is above 3.5. With median $\tilde{x}$ and median absolute deviation $\mathrm{MAD} = \mathrm{median}\left(\left|x_i - \tilde{x}\right|\right)$,

$$
z = 0.6745\,\frac{x - \tilde{x}}{\mathrm{MAD}}
$$

The median and MAD are used instead of the mean and standard deviation so that one huge entry cannot hide itself by inflating the spread. When every entry is the same (a subscription) the MAD is zero, and an entry is flagged only if it is more than twice the usual one.

**Trends.** For a group with at least 6 whole months, the slope of the monthly totals is the Theil–Sen estimate, the median of every pairwise slope, which one odd month cannot drag:

$$
\hat{\beta} = \underset{i < j}{\mathrm{median}}\ \frac{x_j - x_i}{j - i}
$$

It is shown as a percentage of the typical month. A group is listed when the slope is at least 3% a month, or when the average of the last 3 months has moved by 25% or more from the months before.

**Seasonality.** With at least 24 whole months, the seasonal indices of the forecast above are computed per group, and a group is listed when its busiest and quietest months differ by 0.3 or more.
