---
title: REST API
---

{/* 由 scripts/generate_docs.py 根据 integrations/contract/openapi.json 生成的英文参考页翻译而来。 */}

这是供用户、脚本以及以用户身份工作的 Harness 插件使用的完整 CRUD 接口。OpenAPI 文档位于 `/openapi.json`，交互式文档位于 `/docs`。

- `user` 发起的写入会立即提交。可用 `If-Match` 传入上次看到的账簿版本；版本过期时返回 `412`。需要审批时，智能体的直接写入会返回 `403`，应改用[提案](../concepts/proposals.md)。
- 提案接口位于 `/ledgers/{ledger_id}/changes`。批准和拒绝请求需要 JSON 请求体，可以是 `{}`。
- 错误采用 `{"detail": ...}`：`404` 表示未找到，`409` 表示冲突，`412` 表示版本过期，`422` 表示输入无效，`428` 表示缺少版本，`403` 表示不允许。
- `/ui/` 下的网页界面不属于此 API。

## 账户

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| `GET` | `/ledgers/{ledger_id}/accounts` | 列出账户。 |
| `POST` | `/ledgers/{ledger_id}/accounts` | 开立账户。 |
| `POST` | `/ledgers/{ledger_id}/accounts/{account}/close` | 关闭账户。 |
| `PUT` | `/ledgers/{ledger_id}/accounts/{account}/details` | 设置或清除银行资料。 |
| `POST` | `/ledgers/{ledger_id}/accounts/{account}/reconcile` | 核对账户余额。 |
| `GET` | `/ledgers/{ledger_id}/balances` | 读取余额。 |

## 动作

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| `POST` | `/ledgers/{ledger_id}/accounts/{account}/actions/{recipe_id}` | 执行账户配方。 |
| `GET` | `/ledgers/{ledger_id}/kinds` | 列出开户可选的账户类型。 |
| `GET` | `/ledgers/{ledger_id}/profile` | 读取配置档案。 |
| `PUT` | `/ledgers/{ledger_id}/profile` | 更新配置档案。 |
| `GET` | `/ledgers/{ledger_id}/recipe-definitions` | 列出账簿中以数据定义的配方。 |
| `DELETE` | `/ledgers/{ledger_id}/recipe-definitions/{recipe_id}` | 删除配方定义。 |
| `PUT` | `/ledgers/{ledger_id}/recipe-definitions/{recipe_id}` | 添加或替换数据配方。 |
| `POST` | `/ledgers/{ledger_id}/recipe-definitions/{recipe_id}/preview` | The transaction a definition would record for these parameters on this account. Nothing is saved or written. |
| `GET` | `/ledgers/{ledger_id}/recipes` | 列出配方。 |

## 预算

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| `GET` | `/ledgers/{ledger_id}/budgets` | 显示每项预算的本期情况。 |
| `GET` | `/ledgers/{ledger_id}/budgets/suggestions` | 根据最近完整月份的平均值建议月度预算。 |
| `DELETE` | `/ledgers/{ledger_id}/budgets/{budget_id}` | 删除预算。 |
| `PUT` | `/ledgers/{ledger_id}/budgets/{budget_id}` | 设置预算。 |

## 变更

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| `GET` | `/ledgers/{ledger_id}/changes` | 列出变更。 |
| `POST` | `/ledgers/{ledger_id}/changes` | 提交变更。 |
| `GET` | `/ledgers/{ledger_id}/changes/{change_id}` | 读取变更。 |
| `PUT` | `/ledgers/{ledger_id}/changes/{change_id}` | 修改变更。 |
| `POST` | `/ledgers/{ledger_id}/changes/{change_id}/approve` | 批准变更。 |
| `POST` | `/ledgers/{ledger_id}/changes/{change_id}/reject` | 拒绝变更。 |
| `POST` | `/ledgers/{ledger_id}/changes/{change_id}/withdraw` | 撤回变更。 |

## 指令

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| `GET` | `/ledgers/{ledger_id}/directives` | 列出指令。 |
| `POST` | `/ledgers/{ledger_id}/directives` | 添加指令。 |
| `DELETE` | `/ledgers/{ledger_id}/directives/{record_id}` | 删除指令。 |
| `GET` | `/ledgers/{ledger_id}/directives/{record_id}` | 读取指令。 |
| `PUT` | `/ledgers/{ledger_id}/directives/{record_id}` | 更新指令。 |

## 目标

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| `GET` | `/ledgers/{ledger_id}/goals` | 显示每项目标的进度。 |
| `DELETE` | `/ledgers/{ledger_id}/goals/{goal_id}` | 删除目标。 |
| `PUT` | `/ledgers/{ledger_id}/goals/{goal_id}` | 设置目标。 |

## 导入

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| `GET` | `/ledgers/{ledger_id}/import-formats` | 列出可读取的文件格式。 |
| `GET` | `/ledgers/{ledger_id}/imports` | 列出导入。 |
| `POST` | `/ledgers/{ledger_id}/imports` | 上传对账单。 |
| `DELETE` | `/ledgers/{ledger_id}/imports/{import_id}` | 删除导入。 |
| `GET` | `/ledgers/{ledger_id}/imports/{import_id}` | 读取导入。 |
| `GET` | `/ledgers/{ledger_id}/imports/{import_id}/reconciliation` | 比较对账单与账簿。 |
| `POST` | `/ledgers/{ledger_id}/imports/{import_id}/reconciliation/complete` | 把对账单确认的分录标为已核对。 |

## 账簿

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| `GET` | `/ledgers` | 列出账簿。 |
| `POST` | `/ledgers` | 创建账簿。 |
| `GET` | `/ledgers/{ledger_id}` | 读取账簿。 |
| `GET` | `/ledgers/{ledger_id}/options` | 列出服务可修改的账簿选项。 |
| `PUT` | `/ledgers/{ledger_id}/options/{name}` | 设置或移除账簿选项。 |

## 收据

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| `DELETE` | `/ledgers/{ledger_id}/receipts` | 移除未被分录引用的收据。 |
| `GET` | `/ledgers/{ledger_id}/receipts` | 列出账簿文档目录中的图片和 PDF。 |
| `POST` | `/ledgers/{ledger_id}/receipts` | 上传收据。 |
| `POST` | `/ledgers/{ledger_id}/receipts/attach` | 把已保存收据关联到交易。 |
| `GET` | `/ledgers/{ledger_id}/receipts/file` | 读取收据文件。 |

## 定期项目

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| `GET` | `/ledgers/{ledger_id}/recurring` | 显示定期项目及尚未记录的发生项。 |
| `GET` | `/ledgers/{ledger_id}/recurring/suggestions` | 找出重复付款。 |
| `DELETE` | `/ledgers/{ledger_id}/recurring/{item_id}` | 删除定期项目。 |
| `PUT` | `/ledgers/{ledger_id}/recurring/{item_id}` | 设置定期项目。 |

## 税务

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| `DELETE` | `/ledgers/{ledger_id}/tax/marks/{account}` | 清除税务标记。 |
| `PUT` | `/ledgers/{ledger_id}/tax/marks/{account}` | 设置税务标记。 |
| `PUT` | `/ledgers/{ledger_id}/tax/regime` | 设置税务制度。 |
| `GET` | `/ledgers/{ledger_id}/tax/settings` | 读取税务制度和账户标记。 |
| `GET` | `/ledgers/{ledger_id}/tax/summary` | 按类别汇总收入和税务估算。 |

## 交易

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| `GET` | `/ledgers/{ledger_id}/transactions` | 列出交易。 |
| `POST` | `/ledgers/{ledger_id}/transactions` | 添加交易。 |
| `DELETE` | `/ledgers/{ledger_id}/transactions/{transaction_id}` | 删除交易。 |
| `GET` | `/ledgers/{ledger_id}/transactions/{transaction_id}` | 读取交易。 |
| `PUT` | `/ledgers/{ledger_id}/transactions/{transaction_id}` | 更新交易。 |

## 视图

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| `POST` | `/ledgers/{ledger_id}/analytics/breakdown` | 汇总指定日期内的金额。 |
| `POST` | `/ledgers/{ledger_id}/analytics/debt-plan` | A month-by-month payoff plan for the loans and cards with a balance owed. Read-only. |
| `POST` | `/ledgers/{ledger_id}/analytics/forecast` | 预测未来一段时间的余额。 |
| `GET` | `/ledgers/{ledger_id}/analytics/patterns` | 异常大额分录。 |
| `GET` | `/ledgers/{ledger_id}/checks` | 列出账簿中值得检查的问题。 |
| `GET` | `/ledgers/{ledger_id}/due` | 显示有账单日或到期日的账户。 |
| `GET` | `/ledgers/{ledger_id}/financial-position` | 显示资产、负债和净资产。 |
| `GET` | `/ledgers/{ledger_id}/holdings` | 显示投资账户持仓。 |
| `GET` | `/ledgers/{ledger_id}/open-items` | 列出尚未结清的报销、发票、借款和账单。 |
| `GET` | `/ledgers/{ledger_id}/pools` | 显示共享信用额度。 |
| `POST` | `/ledgers/{ledger_id}/reference-rates/refresh` | 清除参考汇率缓存。 |
| `GET` | `/ledgers/{ledger_id}/reference-rates/status` | 读取参考估值开关和缓存新鲜度。 |
| `GET` | `/ledgers/{ledger_id}/reports/income-statement` | 汇总一段时间内的收入和支出。 |
