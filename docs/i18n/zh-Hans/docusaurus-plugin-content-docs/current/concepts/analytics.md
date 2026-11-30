---
title: 分析
---

分析用来回答“我的支出如何变化”和“钱花到了哪里”，代理无需自己汇总或比较分录。所有结果都是从账本计算得到的只读数据。金额保留记账时的原币种，不做转换。

## 明细分析

`get_breakdown`（REST：`POST /ledgers/{id}/analytics/breakdown`；因为样本是结构化数据，所以使用 POST）会汇总所选日期内的支出、收入或净额，再拆分总数。

| 参数 | 含义 |
| --- | --- |
| `measure` | `spending`、`income` 或 `net`（收入减支出，仅能按时间分组）。 |
| `group_by` | `account`、`payee`、`tag`、`year`、`month`、`week`、`weekday` 或 `none`。 |
| `samples` | 要查看的日期集，每个样本占一列。详见下文。 |
| `account`、`text`、`tag` | 仅保留指定账户组、收款方或摘要包含文本的分录，或带指定标签的分录。 |
| `depth`、`top` | 与 `account` 配合使用：保留的账户名层级数，以及需要单独保留的最大 `top` 个分组。其余项合并为 `other`。 |

### 样本

样本是一组日期，其中给出的所有条件都必须同时成立：`months`（1 到 12，应用于每年）、`years`、`days`（月内日期范围 `[from, to]`，负数从月末倒数）、`weekdays`、`start`、`end` 和 `label`。提供多个样本可以并排比较。

- 每年的 11 月：`{"months": [11]}`，并按 `year` 分组。
- 月初第一周与月末最后一周：`{"label": "first", "days": [1, 7]}` 和 `{"label": "last", "days": [-7, -1]}`。
- 周末：`{"weekdays": ["sat", "sun"]}`，并按 `weekday` 分组。

每个样本都会返回覆盖的日历天数和 `per_day` 数值，因为长度不同的样本只有按天比较才公平。如果未指定边界，样本从账本第一笔交易开始，到今天结束，因此不包含未来日期的分录。

按标签分组时，带多个标签的分录会在每个标签下各计一次。`calculate`（`GET /agent/calculate`）会精确计算公式，代理不必自己做算术。

网页界面的“分析”页提供相同的明细分析和几个预设。

## 预测与模式

`get_forecast` 以区间形式预测未来几天的余额；`get_patterns` 用于找出异常分录、上升或下降的类别以及季节性。方法和公式详见[预测](forecasting.md)。网页界面也有“预测”页。
