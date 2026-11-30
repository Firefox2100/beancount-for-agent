---
title: 创建第一本账
---

可以用三种方式创建账本。无论选哪一种，最终都会得到数据目录下的一个子目录，其中包含 `main.beancount`。

## 通过代理

连接代理后（[Codex](../guides/codex.md)、[Claude Code](../guides/claude-code.md)、[DeepSeek Harness](../guides/deepseek-harness.md) 或[其他 MCP 客户端](../guides/other-agents.md)），可以告诉它：

> 创建一本名为 `personal` 的账。我的主要货币是 GBP，同时也使用 CNY 和 USD。

代理会调用 `create_ledger`。创建账本是代理唯一能直接执行的写操作，因为空账本中还没有需要审批的内容。

## 通过 API

```bash
curl -s -X POST localhost:8421/ledgers \
  -H "authorization: Bearer <token>" -H "content-type: application/json" \
  -d '{"id": "personal", "operating_currencies": ["GBP", "CNY", "USD"]}'
```

账本 ID 必须匹配 `^[a-z0-9][a-z0-9_-]{0,63}$`，因为它会成为目录名。

## 复制现有目录

文件系统是真实数据来源。将现有账本目录复制到数据目录后，下次请求就会列出它。如果目录没有边车数据，但文件结构与三种布局之一完全匹配，服务会接管它。其他结构会被拒绝，不会自动转换。详见[账本](../concepts/ledgers.md)。

## 添加账户和期初余额

账本需要先有账户才能记录金额。开立账户以及代理所做的其他变更，都会成为等待你批准的[提案](../concepts/proposals.md)。可以这样开始：

1. 让代理开立账户，例如“开立一个名为 `Assets:Barclays:Current` 的 GBP 活期账户”，同时开立 `Equity:Opening-Balances`。
2. 在 `/ui/` 网页界面批准这两项提案。
3. 让代理记录期初余额：“在 Barclays Current 记录 48,469.17 GBP 的期初余额。”代理会将对方科目记到 `Equity:Opening-Balances`。批准该提案。
4. 让代理查询余额，确认结果。

:::note 为什么 Equity 是负数
每笔分录的合计都是零。期初余额将资金从 `Equity:Opening-Balances`（显示为负数）转入你的账户。这不是债务，而是账本用来表达“这笔钱在开始记账之前已经存在”的方式。详见[实战示例](../guides/worked-examples.md)。
:::

## 日期和开户日期

账户必须先开立，才能被分录使用。任何早于开户日期的分录都会被拒绝。如果要录入早已存在的资产，请将账户开立日期设为最早分录的日期。工具不能修改开户日期，但可以在 [Fava](../guides/fava.md) 中编辑。
