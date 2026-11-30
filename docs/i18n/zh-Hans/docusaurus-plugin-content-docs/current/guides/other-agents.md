---
title: 其他代理（MCP）
---

任何能通过 HTTP 使用 Model Context Protocol 的代理都可以连接本服务。MCP 是通用界面：它无状态，提供精选的[工具](../reference/mcp-tools.md)，不需要插件也能工作。

## 连接

以 `BEANCOUNT_MCP_MCP_ENABLED=true` 运行服务。可流式 HTTP 端点为：

```text
http://<host>:<port>/mcp
```

将不记名令牌作为 `Authorization: Bearer <token>` 发送。大多数客户端会在服务器配置中将它设为标头。例如，使用 `.mcp.json` 风格配置的客户端可以写：

```json
{
  "mcpServers": {
    "beancount": {
      "type": "http",
      "url": "http://127.0.0.1:8421/mcp",
      "headers": { "Authorization": "Bearer <token>" }
    }
  }
}
```

服务器自带的指令会告诉模型：先调用 `list_accounts`；日常事件优先使用 `record_expense`、`record_income` 和 `record_transfer`；账户特定操作使用 `list_recipes` 和 `perform_recipe`；每个变更都会等待批准。

## 模型能做什么

- 只读工具：`list_ledgers`、`list_accounts`、`list_account_types`、`get_balances`、`search_transactions`、`get_open_items`、`get_due`、`get_credit_pools` 和 `list_recipes`。
- 提案工具：`record_expense`、`record_income`、`record_transfer`、`reconcile_account`、`open_account`、`close_account`、`perform_recipe`、`amend_transaction` 和 `delete_transaction`。
- 代理可以用 `list_my_proposals` 和 `withdraw_proposal` 查看或撤回自己的提案。
- `request_approval` 请支持征求的客户端向用户展示已保存的确切操作。用户明确回答 true 时批准该提案；拒绝、取消或其他任何答案都会让它保持 pending。在不支持征求的客户端上，它只返回提案，供客户端现有审核流程使用。
- `create_ledger` 是唯一的直接写操作。

每个工具都带注解（`readOnlyHint`、`destructiveHint`）和标签（`read`、`propose`、`recipe`、`admin`），客户端因此可以隐藏或限制指定组。所有接收账本的工具都使用同一个可选参数名 `ledger`，客户端或代理服务可以统一注入或隐藏。

## 批准

实现 MCP 征求的客户端可以通过 `request_approval` 批准一份确切提案。问题由服务生成，并包含已保存操作；模型既不提供问题，也不提供操作内容。客户端应该将征求交给人，无人能回答时以安全失败结束。这一模式信任客户端将 MCP 征求实现为用户边界。

如果没有征求功能，请使用[网页界面](web-interface.md)，或手动调用 REST API。宿主插件也可以提供自己的用户专属边界，例如 [Claude Code](claude-code.md) 和 [DeepSeek Harness](deepseek-harness.md)。

## 向模型提供指南

插件自带一项技能，说明账本的建模方式：复式记账、账户类型、币种、未结项和余额检查。不支持插件的客户端可以将 `integrations/claude-code/skills/beancount/SKILL.md` 的文本贴入自己的指令。熟悉 Beancount 的模型不太需要；本地或较小的模型通常受益最大。

## 不要让代理接触令牌

只将令牌提供给 MCP 连接。如果宿主还向模型提供 shell 或文件工具，请确保它无法读取环境、保存令牌的配置文件或数据目录。详见[安全模型](../concepts/security.md)。
