---
title: 视图
---

视图是只读摘要，用来回答“哪些还没结清、已经到期或仍可用”，代理无需自己汇总分录。它们由服务计算（`ledger/views.py`），代理和 API 都可以访问。

## 未结项

`get_open_items`（REST：`GET /ledgers/{id}/open-items?account=`）列出应收和应付账户中尚未结清的内容。有链接的项目按链接分组，并显示每种币种的剩余金额。没有链接的分录（例如未匹配的付款）会汇总为净额。在应收账户中正数代表未收，在应付账户中负数代表未付。

## 到期

`get_due`（REST：`GET /ledgers/{id}/due?within_days=&today=`）适用于 `Liabilities:` 下、配置了 `statement_day` 或 `due_day` 的账户。每个账户都会返回：

- 每种币种的欠款，包括未出账金额。
- 下一个账单日、到期日，以及距到期的天数。
- 已设置的自动还款账户。

提供 `within_days` 时，只返回该窗口内有余额到期的账户。短月会正确处理：到期日设为 31 日时，在日数较少的月份使用月末最后一天。

## 信用额度池

`get_credit_pools`（REST：`GET /ledgers/{id}/pools?today=`）显示每个池的限额、已用额度和可用额度。多张卡可以共享一个限额：配置中的池有一个限额，已用额度是所有成员的负债，包括 `Unbilled` 等子账户。币种转换使用账本的 `price` 指令。

如果某币种没有兑换到限额币种的价格，该金额会列在 `unconverted` 中，不计入总数。

:::caution 一个池只有一个限额
每个池只能在一种币种下设置一个限额。如果银行为一张卡分别设定了两个币种的限额，并有自己的临时换算方式，本功能无法精确跟踪，应以银行显示的数字为准。很多人不会将这类卡加入信用池。
:::

## 财务状况

`get_financial_position`（REST：`GET /ledgers/{id}/financial-position?interval=&points=&today=`）回答“我的财务状况随时间如何变化”。它最多返回十二个周或月节点上的资产、负债和净资产，并按账户给出资产分配。所有数值都保留记录时的原币种。

### 参考价值

如果账本设置了本位币，每个总数还可以带有按服务获取的汇率换算的**近似参考价值**。这些数值只供阅读，永远不用于生成分录，并会标记 `approximate`。如果某币种没有汇率，服务会报告缺失，不会猜测。

参考汇率**默认关闭**。将 `BEANCOUNT_MCP_REFERENCE_RATES_ENABLED=true` 后，服务会向 [Frankfurter](https://frankfurter.dev)（或 `BEANCOUNT_MCP_REFERENCE_RATES_URL` 指定的自托管实例）请求汇率，并在磁盘上缓存。请求只包含币种代码和日期，不包含金额或账户。默认情况下，缓存汇率在 24 小时内保持新鲜，之后的 12 小时仍可返回旧值，同时在后台刷新。如果提供商某天没有汇率，服务会使用最近的已知值并明确说明。用户可以通过 `POST /ledgers/{id}/reference-rates/refresh` 清空缓存；`GET .../reference-rates/status` 会报告缓存状态。

## 服务不负责调度

服务不会安排定时任务。宿主可以定期读取这些视图，例如在会话开始时检查，再将相应操作作为提案交给你批准。
