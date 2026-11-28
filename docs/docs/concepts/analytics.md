---
title: Analytics
---

Analytics answers *how does my spending compare* and *where does the money go*, so an agent never adds up or compares postings itself. Everything is read-only and computed from the ledger. Amounts stay in the currencies they were booked in and nothing is converted.

## Breakdown

`get_breakdown` (REST: `POST /ledgers/{id}/analytics/breakdown`, a POST only because the samples are structured) adds up spending, income or net over chosen days and splits the totals.

| Parameter | Meaning |
| --- | --- |
| `measure` | `spending`, `income` or `net` (income less spending; only groupable by time). |
| `group_by` | `account`, `payee`, `tag`, `year`, `month`, `week`, `weekday` or `none`. |
| `samples` | The days to look at, one column each. See below. |
| `account`, `text`, `tag` | Only that account group, entries whose payee or narration contains the text, or entries with the tag. |
| `depth`, `top` | With `account`: name segments to keep. Keep the biggest `top` groups and add up the rest as `other`. |

### Samples

A sample is a set of days, and everything it gives must hold: `months` (1 to 12, in every year), `years`, `days` as a range of the month `[from, to]` (negative counts from the end), `weekdays`, `start` and `end`, and a `label`. Give several samples to compare them side by side.

- *November of every year*: `{"months": [11]}` grouped by `year`.
- *First week of the month against the last*: `{"label": "first", "days": [1, 7]}` and `{"label": "last", "days": [-7, -1]}`.
- *Weekends*: `{"weekdays": ["sat", "sun"]}` grouped by `weekday`.

Each sample reports the number of calendar days it covers and a `per_day` figure, because samples of different length are only fair to compare per day. A sample starts at the first transaction in the ledger and ends today unless it says otherwise, so future-dated entries are left out.

An entry with several tags is counted under each when grouping by tag. `calculate` (`GET /agent/calculate`) evaluates a formula exactly, for any arithmetic the agent would otherwise do itself.

The web interface has an Analytics page with the same breakdown and a few presets.

## Forecasts and patterns

`get_forecast` projects balances over the coming days as a range, and `get_patterns` finds unusual entries, rising or falling categories and seasonality. Their methods are described, with the formulas, in [Forecasting](forecasting.md). The web interface has a Forecast page.
