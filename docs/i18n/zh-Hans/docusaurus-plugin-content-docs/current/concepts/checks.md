---
title: 账本检查
---

`get_checks`（REST：`GET /ledgers/{id}/checks?stale_days=`）会列出账本中值得查看的情况。该视图只读且保守：每项结果只说明发现了什么，决定留给人，或者留给随后按常规流程提案的代理。

| 类型 | 级别 | 含义 |
| --- | --- | --- |
| `ledger_error` | warning | 账本存在解析、记账或余额错误。 |
| `overdrawn` | warning | 现金、储蓄或钱包账户低于零，通常表示缺少一笔收入或转账。 |
| `duplicate` | warning | 日期、文本、账户和金额都相同的分录。定期项会被跳过。 |
| `stale_balance` | info | 账户有余额，但超过 `stale_days` 天（默认 45 天）没有与银行核对，或从未核对。 |
| `uncategorised` | info | 分录所在账户名含有 *uncategorised*、*unknown* 或 *unsorted*。 |
| `pending` | info | 带 `!` 标记、尚未确认的分录。 |
| `future` | info | 日期晚于今天的分录。 |
| `unused` | info | 空账户在 180 天内没有任何记账，可能适合关闭。 |

网页界面的总览会在“值得看看”下列出前几项结果。
