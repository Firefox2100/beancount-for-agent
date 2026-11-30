---
title: 集成
---

MCP 是通用的无状态界面：服务不保存会话状态，也没有固定账本模式。宿主能更好处理的内容，例如将会话限定在一本账、隐藏工具或在宿主内批准，都应由对应宿主的插件实现。

## 工作区

`integrations/` 是 pnpm 工作区（`pnpm-workspace.yaml` 和私有根 `package.json`）。用 `pnpm install` 安装，用 `pnpm test` 测试。

| 包 | 用途 |
| --- | --- |
| `contract/` | 生成的 `openapi.json` 和 `mcp-tools.json`，不是包。 |
| `client` | `@beancount-mcp/client`，无依赖的 REST API ESM 客户端，带变更审核格式化器。使用普通 JavaScript 和 JSDoc。 |
| `codex` | 可移植的桌面本地 Codex 插件：MCP manifest、初始化和财务技能。 |
| `claude-code` | Claude Code 插件，使用 Node 脚本和 JSON。 |
| `dsh` | DeepSeek Harness 插件 `dsh-beancount`，使用 TypeScript。 |

## 合约

`integrations/contract/` 由 `uv run python scripts/export_contract.py` 生成。使用 `--check` 检查；文件过期时命令会失败，也有单元测试执行该检查。修改任何路由、工具或 schema 后都要重新生成。**集成只与这些文件进行测试，绝不直接针对 Python 代码。**工具名和 schema 是插件依赖的合约，修改它们属于破坏性变更。

## 插件规则

- 批准必须经过宿主控制的界面或 API 路由，或经过从已保存提案生成问题的 MCP 征求。不得向代理公开通用批准工具，不记名令牌不得进入代理的 shell 或文件。
- 面向代理的插件文本绝不能提到 REST API 或批准命令。有测试会检查 Claude Code 技能。
- 宿主安装插件后无法访问 `../client`，因此每个集成在安装后都必须自包含。Shell 插件不需要 Node。
- 宿主如果可以隐藏或注入参数，应该将当前账本保存在插件中，并从模型看到的工具 schema 中删除账本参数。

## Claude Code

`integrations/claude-code` 包含 `.claude-plugin/plugin.json`（带 `url` 和敏感 `api_token` 选项）、`.mcp.json`、钩子（SessionStart 简报和 PreToolUse 防护）、一项技能，以及只供用户使用的审核命令技能。审核脚本位于 `scripts/`，不在 `bin/`，因为插件的 `bin/` 会加入代理的 `PATH`。

仓库根目录的 marketplace 文件（`.claude-plugin/marketplace.json`）使插件能从 checkout 安装。只供用户的命令使用 `disable-model-invocation: true`。

## Codex

`integrations/codex` 使用可移植的 Agent Plugins 布局：根 `plugin.json`、根 `mcp.json` 和技能。MCP manifest 指向 Docker 默认回环端点，并声明 bearer API key 身份验证，所以包内不存储凭据。每个用户都在本机运行自己的服务，因此这是桌面本地插件。设置技能要求 MCP 征求向 `approvals_reviewer = "user"` 展示。`request_approval` 是 MCP 中唯一能处理提案的路径，并与原始客户端会话绑定。

## DeepSeek Harness

`integrations/dsh` 遵循 `dsh-ai-providers` 和 `dsh-rws-tarot` 的结构：TypeScript、tsdown、vitest 和 Schemastery。

**兼容性。** DSH 仍处于公开测试阶段，补丁版本之间也可能破坏兼容。`scripts/dsh-compat.mjs` 是已测试版本和允许范围的唯一真实来源。在包中运行 `pnpm sync:dsh` 将锁定版本和范围写入 `package.json` 及工作区，绝不手动编辑。只有完成全套测试后才能说“已在某版本测试”；版本范围只表示“可在其上安装”。

**`src/` 布局：**

| 文件 | 职责 |
| --- | --- |
| `settings.ts` | 可变设置，在需要时调用 `.get()` 读取。 |
| `finance.ts` | 服务包装。每次调用时从凭据库解析令牌；模型调用在其会话中标识为代理，页面调用标识为用户。 |
| `format.ts` | 面向模型的简短纯文本。 |
| `types.ts`、`state.ts` | 会话状态：账本和工具组，保存在插件的存储域中（`store.ts`，每个会话 ID 一条记录）。会话投影只计算从日志推导出的已结束轮次。 |
| `tools.ts` | 已分组的 `finance_*` 工具，以及将 pending 提案作为卡片交给用户的 `finance_review`。 |
| `review.ts` | 卡片文案（Markdown 形式的确切分录）和用户答案的含义。由 DSH 自带问题卡渲染。 |
| `guard.ts` | `tools/pre-execute` 策略。 |
| `routes.ts` | 停靠页调用的 `Request` 处理函数，注册在 DSH 已认证的 `/api` 通道下。 |
| `store.ts` | 保存账本和工具组的存储域。DSH 会话日志只为自己的实验包保存插件记录，所以插件数据放在这里。 |
| `index.ts` | 注册：投影、带条件的工具、防护、`/finance` 命令、技能和路由。 |
| `client/` | 右侧停靠页和设置选项卡（React、CSS modules）。 |

**为什么使用路由而不是命令。**页面调用路由时，内容不会进入会话日志或对话。人工命令只用于键盘快捷方式。

## 添加代理操作

1. 将操作添加到 `AgentService`。
2. 将 MCP 工具（`mcp_server/server.py`）和代理路由（`api/routers/agent.py`）作为轻量适配器添加。
3. 重新生成合约和文档（`scripts/export_contract.py`、`scripts/generate_docs.py`）。
4. 更新需要公开它的每个插件及技能。如果 Claude Code 技能遗漏一个写工具，测试会失败。
5. 在每一层添加测试。

## 参考页

`docs/docs/reference/` 是生成的：配方来自配方注册表，MCP 工具和两个 API 来自合约。修改后运行 `uv run python scripts/generate_docs.py`，并用 `--check` 验证。`docs/` 中的其他内容手工编写。
