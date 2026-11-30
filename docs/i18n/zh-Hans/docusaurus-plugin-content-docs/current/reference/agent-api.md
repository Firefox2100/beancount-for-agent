---
title: 智能体 API
---

{/* 由 scripts/generate_docs.py 根据 integrations/contract/openapi.json 生成的英文参考页翻译而来。 */}

智能体 API 通过 HTTP 提供与 [MCP 工具](mcp-tools.md)相同的操作，供注册原生工具的 Harness 插件使用。它与 MCP 工具共用服务层，因此账户匹配、配方选择、宽松输入和银行资料遮蔽的行为一致。

- 调用方始终按智能体处理，不受 `X-Actor` 的值影响。客户端和会话分别来自 `X-Client-Id` 与 `X-Session-Id`。
- 所有写入都只创建提案。这里不能批准提案；用户通过 [REST API](rest-api.md) 审批。
- 每个请求的 `ledger` 字段都可选，插件可以在自己的会话中保存当前账簿。只有一个账簿时始终可以省略。
- 服务启用令牌时，请发送 `Authorization: Bearer <token>`。

## 智能体

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| `GET` | `/agent/account-types` | 账户类型。 |
| `GET` | `/agent/accounts` | 列出智能体可见的账户；敏感银行资料会被遮蔽。。 |
| `POST` | `/agent/accounts/close` | 关闭账户。 |
| `POST` | `/agent/accounts/open` | 开立账户。 |
| `POST` | `/agent/actions` | 提议在账户上执行配方。。 |
| `POST` | `/agent/analytics/breakdown` | 汇总指定日期内的支出或收入。 |
| `POST` | `/agent/analytics/debt-plan` | 按月规划贷款和信用卡还款。 |
| `POST` | `/agent/analytics/forecast` | 预测未来一段时间的余额。 |
| `GET` | `/agent/analytics/patterns` | 异常大额分录。 |
| `GET` | `/agent/balances` | 读取余额。 |
| `GET` | `/agent/budgets` | 显示本期预算、已花金额。 |
| `GET` | `/agent/budgets/suggestions` | 根据历史记录建议预算。 |
| `GET` | `/agent/calculate` | 精确计算公式。 |
| `GET` | `/agent/capabilities` | 列出当前部署向智能体开放的能力。 |
| `GET` | `/agent/checks` | 列出账簿中值得检查的问题。 |
| `GET` | `/agent/credit-pools` | 读取共享信用额度。 |
| `GET` | `/agent/due` | 读取近期到期款项。 |
| `POST` | `/agent/expenses` | 记录支出提案。 |
| `GET` | `/agent/financial-position` | 读取财务状况。 |
| `GET` | `/agent/goals` | 储蓄目标：。 |
| `GET` | `/agent/holdings` | 显示投资账户持仓。 |
| `GET` | `/agent/imports` | 列出用户上传的对账单。 |
| `GET` | `/agent/imports/{import_id}` | 读取一份已上传对账单。 |
| `POST` | `/agent/imports/{import_id}/proposal` | 把新增行作为批次提交审批。 |
| `POST` | `/agent/imports/{import_id}/reconciliation/proposal` | 提议把对账单确认的分录标为已核对。 |
| `POST` | `/agent/income` | 记录收入提案。 |
| `GET` | `/agent/ledgers` | 列出账簿。 |
| `POST` | `/agent/ledgers` | 创建账簿。 |
| `GET` | `/agent/open-items` | 读取未结项目。 |
| `GET` | `/agent/proposals` | 列出本客户端提交的提案。 |
| `GET` | `/agent/proposals/{change_id}` | 按 ID 读取一项提案。 |
| `POST` | `/agent/proposals/{change_id}/withdraw` | 撤回提案。 |
| `GET` | `/agent/receipts/read` | 读取已保存收据的文字。 |
| `GET` | `/agent/recipes` | 读取配方。 |
| `POST` | `/agent/recipes/preview` | 预览配方定义会生成的交易。 |
| `POST` | `/agent/reconciliations` | 提交余额核对提案。 |
| `GET` | `/agent/recurring` | 显示定期项目及其逾期或即将到期的发生项。 |
| `GET` | `/agent/recurring/suggestions` | 找出历史中重复出现但尚未建立定期项目的付款。 |
| `POST` | `/agent/recurring/{item_id}/proposal` | 提议记录一次定期项目。 |
| `GET` | `/agent/reference-rates/status` | 读取参考汇率缓存状态。 |
| `GET` | `/agent/reports/income-statement` | 汇总一段时间内的收入和支出。 |
| `POST` | `/agent/setup` | 提议新增、修改或删除设置。 |
| `GET` | `/agent/setup/{item}` | 读取此类设置的 schema 和现有项目。 |
| `POST` | `/agent/statements` | 保存从文档读取的对账单行以供核对。 |
| `GET` | `/agent/tax` | 给出一个纳税年度的参考摘要。 |
| `GET` | `/agent/transactions` | 分页读取匹配的交易。 |
| `GET` | `/agent/transactions/{transaction_id}` | 按 ID 读取一笔交易。 |
| `POST` | `/agent/transactions/{transaction_id}/amend` | 提议修正已记录交易。 |
| `POST` | `/agent/transactions/{transaction_id}/deletion` | 提议删除已记录交易。 |
| `POST` | `/agent/transfers` | 记录转账提案。 |
