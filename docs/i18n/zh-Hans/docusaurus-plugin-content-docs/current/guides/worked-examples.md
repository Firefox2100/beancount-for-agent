---
title: 实战示例
---

每个示例都展示你说什么、代理会提议什么，以及它在账本中的含义。金额和名称均为虚构。

## 带期初余额的活期账户

> 开立一个 GBP 活期账户 `Assets:Barclays:Current`，再开立 `Equity:Opening-Balances`。然后记录 48,469.17 GBP 的期初余额。

代理先提交两份 `open_account` 提案。你需要批准，因为分录不能使用尚未开立的账户。然后它会提议：

```beancount
2026-11-25 * "Opening balance"
  Assets:Barclays:Current       48469.17 GBP
  Equity:Opening-Balances      -48469.17 GBP
```

净资产是资产减负债，此时为 48,469.17。负的权益余额只是说明这笔钱的来源。

## 日常支出

> 我用现金钱包花 12.50 买了午餐，记在食品下。

`record_expense` 发现钱包是 `cash` 账户，使用它的 `spend` 配方：

```beancount
2026-11-26 * "Lunch"
  Expenses:Food       12.50 GBP
  Assets:Cash:Wallet -12.50 GBP
```

账户名可以宽松填写，例如 `wallet` 和 `food`。如果多个账户匹配，代理会收到候选列表，然后重试。

## 双币信用卡

假设一张中国银行风格的卡同时持有 CNY 和 USD，你在境外用 GBP 消费。

**设置。**开立 `Liabilities:BoC:Platinum`（类型 `credit_card`，币种 CNY 和 USD），以及子账户 `Liabilities:BoC:Platinum:Unbilled`。在网页界面设置账单日、到期日和自动还款账户。

**GBP 购买。**让代理记录在药店的 18.65 GBP `purchase`。金额先用原币种等待在 Unbilled 账户：

```beancount
2026-11-24 * "Knights Dispensing Chemist" "Medicine"
  Expenses:Health:Medicine                  18.65 GBP
  Liabilities:BoC:Platinum:Unbilled        -18.65 GBP
```

**银行当场换算的购买**，例如 39.04 USD 按 261.19 CNY 入账，会使用账单金额记录，并将原始金额保存为元数据：

```beancount
2026-11-12 * "Meta Platform" "Gaming"
  original-amount: "39.04 USD"
  Expenses:Gaming          261.19 CNY
  Liabilities:BoC:Sub     -261.19 CNY
```

**账单。**银行出账单后，将未出账购买的实际入账金额告诉代理。它会提议 `close_statement`：按银行实际金额将等待在 Unbilled 的 GBP 转为账单币种。不需要损益账户。

**还款。** `pay_card` 同时接收借记账户的实际扣款额和信用卡的实际结清额，因为跨币种还款的汇率由银行决定：

```json
{
  "from_account": "Assets:BoC:Current",
  "payments": [{ "paid": "1980.50 CNY", "cleared": "1980.50 CNY" }]
}
```

付款币种与账单不同时，两个都要提供：`"paid": "250 GBP"`、`"cleared": "2310.20 CNY"`。

如果信用卡在到期日自动还款，请在卡的账户配置中设置自动还款账户，并在扣款真正离开你的账户后让代理记录。服务不运行定时任务。

## 由他人还款的卡

如果副卡账单由父母支付，最简单的方式是将它按普通信用卡跟踪。父母还款时，将它记为赠与：

> 我的父母偿还了副卡账单，1,650.74 CNY。

使用 `pay_card`，将 `Income:Family:Parents` 作为付款账户。负债因此由收入结清，不是你自己的资金。原支出仍然可见，净资产不受影响。

## 他人欠你的钱

> 我借给朋友 50 GBP。

带 `lend` 配方的 `receivable` 账户会开立一个项目，并生成链接（`^claim-a1b2c3`）。对方归还时，`collect` 使用该链接结清。如果不指定金额，则结清所有未结项。`get_open_items` 显示仍未收回的金额。

## 修正错误

日期或文本错误的分录可以通过提案更正：

> 11 月 26 日的购买实际发生在 25 日。

代理用 `search_transactions` 找到各笔分录，再分别提议 `amend_transaction`。日期、收款方、摘要和标签可以改变。如果金额或账户错了，需要删除后重新记录。账户开立日期不能通过工具更改，请在 [Fava](fava.md) 中编辑。

## 与对账单核对

> 银行显示活期账户在 11 月 30 日的余额为 48,420.12。

`reconcile_account` 会针对该日期提议余额断言。如果账本不一致，它会被拒绝并显示差额。如果你希望将差额记入调整账户（例如一个调整费用账户），可以同时提供 pad 账户。
