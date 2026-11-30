---
title: 代理会收到什么
---

下面三项设计让代理界面保持精简，也让上下文有限的模型能够正常使用。

## 提案返回摘要

代理创建的每个提案都会返回常规字段（ID、状态、备注和提案人），以及一份 `summary`：包含的记录数、首末日期、涉及的账户、每种币种的资金变动，以及前几条记录的单行摘要。只有小型变更（不超过五条记录）才会在返回值中附上完整 `operation`。如果是导入两百行对账单这类大型变更，`operation` 为空；需要时可以调用 `get_proposal` 并请求 `full` 取回完整内容。`list_my_proposals` 始终只返回摘要。

每个提案也包含 `provenance`，说明其来源，以便代理解释，人也能在收件箱中查看。来源可以是配方（以及具体配方）、对账单导入（对账单和行）、定期项（以及具体发生日）、对账、设置变更，或附件收据。

## 搜索按页返回

`search_transactions` 返回 `total`、`offset`、`next_offset` 和交易列表。要取下一页，将 `next_offset` 作为新的 `offset`。每次最多返回一百笔。`get_transaction` 可以按 ID 查找单笔交易；账本检查、未结项、导入匹配和提案中也会显示该 ID。

## 失败有稳定代码

失败结果保留易读消息，同时添加稳定的 `code`。当补救方式适合结构化表达时，也会放在命名字段中。REST 会将它们放在响应体里；MCP 消息则以代码开头。

| 代码 | 含义 | 字段 |
| --- | --- | --- |
| `ambiguous_account` | 名称匹配多个账户 | `candidates`、`query` |
| `unknown_account` | 名称不匹配任何账户 | `candidates`（最接近的候选）、`query` |
| `unresolved_currency` | 金额需要明确写出币种 | `field`、`currencies` |
| `missing_profile_setting` | 配方需要的账户配置不存在 | `setting` |
| `import_category_incomplete` | 对账单行仍缺少账户 | `lines` |
| `stale_version` | 提供版本后账本已经变更 | |
| `proposal_conflict` | 提案目标在提案后被修改 | |
| `ledger_rejected` | 变更会引入账本错误 | `errors` |
| `user_only` | 仅用户可执行 | |
| `unsupported_recipe`、`not_found`、`statement_refused`、`receipt_refused`、`invalid_request` | 其他错误 | |

## 只注册部分工具

小型模型面对四十个工具时容易选错。`MCP_TOOL_GROUPS` 可以让部署只注册需要的组：`core`、`planning`、`statements`、`receipts`、`setup`。DeepSeek Harness 会针对每个会话切换自己的工具组。
