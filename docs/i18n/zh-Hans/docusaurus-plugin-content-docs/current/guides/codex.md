---
title: Codex
---

`integrations/codex` 中的桌面本地插件将 Beancount MCP 连接、财务指南和人工批准入门检查打包在一起。它使用可移植的 Agent Plugins manifest，默认连接 Docker 端点 `http://127.0.0.1:8000/mcp`。

## 安装前

运行服务，开启 MCP 并设置不记名令牌。插件声明 bearer API key 身份验证，因此 Codex 会要求将令牌作为连接数据提供。令牌不包含在插件归档或指令中。如果服务不在默认回环 URL，连接前请修改已安装副本中的 `mcp.json`。

将仓库根目录注册为本地 Codex marketplace，然后从中安装 `beancount-mcp` 并运行它的设置技能。当前 Codex CLI 使用仓库的 `.agents/plugins/marketplace.json`，以及集成内的 `.codex-plugin/plugin.json` 和 `.mcp.json`。在启动 Codex 的环境中设置 `BEANCOUNT_MCP_AUTH_TOKEN`，绝不将其值写入仓库。修改包或配置后，请开始新对话，因为已有对话不会重新加载插件工具。

## 人工批准

`request_approval` 使用 MCP 征求。服务加载 pending 提案，将其已保存的确切操作放入提示，并只有在征求返回明确 true 后才提交。模型只提供提案 ID，不能编写提示或其内容。拒绝、取消、无法显示提示、提案过期或不同客户端会话都会让它保持 pending。

请将 Codex 的批准审核者保持为人：

```toml
approval_policy = { granular = { mcp_elicitations = true } }
approvals_reviewer = "user"

[plugins."beancount-mcp".mcp_servers.beancount]
enabled = true
default_tools_approval_mode = "auto"

[plugins."beancount-mcp".mcp_servers.beancount.tools.request_approval]
approval_mode = "approve"
```

如果你已经使用粒度化批准策略，请将 `mcp_elicitations = true` 合并进去，不要替换无关设置。财务批准不得使用 `approvals_reviewer = "auto_review"`。单工具 `approve` 模式表示工具调用本身不再多问一次；由服务器所有的征求仍然是可以提交提案的那个决定。

## 检查连接

在新对话中，让 Codex 列出账本或账户。如果要端到端测试批准，请让它创建一份无害提案，检查征求中显示的确切操作，然后先取消一次，确认提案仍保持 pending。只批准你真正希望记录的提案。Pending 列表、完整提案详情和已处理历史始终可以通过工具和网页界面查看。
