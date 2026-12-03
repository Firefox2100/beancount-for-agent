---
title: Codex
---

`integrations/codex` 中的桌面本地插件将 Beancount MCP 连接、财务指南和人工批准入门检查打包在一起。它带有当前 Codex 的兼容布局和一份可移植的 MCP manifest，并使用本地发布的端点 `http://127.0.0.1:8421/mcp`。

## 安装前

**这个集成是可选的，并且需要 TLS。** Codex 的连接使用 OAuth，而身份提供方只会重定向到 HTTPS 地址，所以服务必须能通过 HTTPS 访问（前面放一个反向代理），并且 `BEANCOUNT_MCP_PUBLIC_URL` 必须是那个地址。不使用 Codex 的部署应让 `BEANCOUNT_MCP_OIDC_ENABLED` 保持默认值 `false`：其他一切（API、网页界面、Claude Code、DeepSeek Harness）继续使用普通的不记名令牌，OIDC 模式只额外保护 `/mcp`。

运行服务时同时开启 MCP 和 OIDC。插件声明了 OAuth 发现，所以 Codex 会通过配置的上游 OIDC 提供方让用户登录，并保存得到的 MCP 令牌。服务只接受配置的身份声明及其值。如果服务不在默认回环 URL 上，请在安装前同时修改 `integrations/codex/mcp.json` 和 `integrations/codex/.mcp.json` 中的 URL。

不需要克隆任何东西。把该仓库添加为 Codex marketplace，固定到与你的服务匹配的发布版本，然后安装插件：

```bash
codex plugin marketplace add Firefox2100/beancount-for-agent --ref v1.1.0
codex plugin add beancount-mcp@beancount-for-agent
```

插件与服务使用相同的版本号。完成它的连接设置并运行它的设置技能。更改或重新安装插件包后请开始新的对话，因为已有对话不会重新加载插件工具。

## 工具与指南

`beancount` 技能与 Claude Code 和 DeepSeek Harness 插件携带相同的指南（有测试让三者保持同步）：记录和查询财务、拆分收据、支出分类汇总、预测、税务、持仓和债务计划。差别只在于宿主能做什么：Codex 不能把聊天附件存为收据，所以收据要先在网页界面中保存。

该连接有意不包含任何凭据辅助程序或带令牌的环境变量引用。在所有受支持的桌面平台上，凭据的存储都由 Codex 负责。

## 人工批准

`request_approval` 使用 MCP 征求，与 Claude Code 插件所用的机制相同（在最新的 MCP 版本上，服务返回问题，客户端带着你的答案再次调用；在较旧的版本上，则在调用过程中询问）。服务加载待处理的提案，把其已保存的确切操作放进提示，并且只有在征求返回明确的 true 时才提交。模型只提供提案 ID，不能编写提示或其内容。拒绝、取消、无法显示提示、提案已过期或客户端会话不同，都会让它保持待处理。

请将 Codex 的批准审核者保持为人：

```toml
approval_policy = { granular = { sandbox_approval = true, rules = true, request_permissions = true, mcp_elicitations = true } }
approvals_reviewer = "user"

[plugins."beancount-mcp@beancount-for-agent".mcp_servers.beancount]
enabled = true
default_tools_approval_mode = "auto"

[plugins."beancount-mcp@beancount-for-agent".mcp_servers.beancount.tools.request_approval]
approval_mode = "approve"
```

如果你已经在使用 granular 批准策略，请把 `mcp_elicitations = true` 合并进去，而不是替换无关的设置。Codex 要求四个字段（`sandbox_approval`、`rules`、`request_permissions`、`mcp_elicitations`）都存在：字段更少的表会因 `missing field` 加载失败，之后任何 `codex` 命令都无法使用。`true` 表示该类别仍可能向你询问。不要为财务批准使用 `approvals_reviewer = "auto_review"`。逐工具的 `approve` 模式表示工具调用本身不会多问一个多余的问题；真正能提交提案的仍是由服务端拥有的征求。

## 检查连接

在新的对话中，请 Codex 列出账本或账户。要做端到端的批准测试，请让它创建一个无害的提案，查看征求中显示的确切操作，并先取消一次以确认它仍保持待处理。只批准你确实想记录的提案。待处理的提案、完整的提案详情和已处理的历史仍可通过工具和网页界面查看。
