---
title: 架构
---

## 分层

```text
             ┌──────────────┐   ┌──────────────┐   ┌────────────┐
 插件 ─▶   FastAPI REST       FastMCP        网页界面   ◀─ 用户
             └──────┬───────┘   └──────┬───────┘   └─────┬──────┘
                    └───────────┬──────┴─────────────────┘
                          服务层（异步）
                       pydantic 模型 · 业务逻辑
                                │
                         账本引擎（Beancount）
                                │
                            账本文件
```

- 服务代码是异步的。解析、记账和文件 I/O 等阻塞式 Beancount 工作在工作线程中执行，绝不阻塞事件循环。
- 服务边界上的每个输入、输出和领域对象都由 Pydantic 建模。原始 Beancount 指令对象不会越过边界。
- 业务逻辑放在服务层。FastAPI 处理器、MCP 工具和网页界面都是同一组服务上的轻量适配器，不会出现行为分叉。
- 保持各层分开：模型、账本引擎、服务和传输层。传输层不应知道 Beancount 内部细节。

## 仓库布局

| 路径 | 内容 |
| --- | --- |
| `src/beancount_mcp/models/` | Pydantic 模型：操作、账户、资料、配置、变更和视图。 |
| `src/beancount_mcp/ledger/` | 引擎：文件布局、边车数据、解析与读取、编辑、存储、验证和视图。 |
| `src/beancount_mcp/recipes/` | 每种账户类型一个模块，另有宽容输入的共享辅助函数和注册表。 |
| `src/beancount_mcp/services/` | `LedgerService`、`ChangeService`、`ActionService`、`ProfileService`、`ViewService` 和两个代理界面共用的意图层 `AgentService`。 |
| `src/beancount_mcp/api/` | FastAPI 应用、路由、身份验证中间件和依赖。 |
| `src/beancount_mcp/mcp_server/` | FastMCP 工具集。 |
| `src/beancount_mcp/ui/` | Jinja 网页界面、会话处理和模板。 |
| `integrations/` | pnpm 工作区：生成的合约、共享客户端、Claude Code 和 DeepSeek Harness 插件。 |
| `scripts/` | `export_contract.py` 和 `generate_docs.py`。 |
| `docs/` | 本文档站点。 |
| `tests/` | `unit_test/`（纯逻辑）和 `integration_test/`（使用临时账本测试 API）。 |

## 对外界面

- REST API（`api/`）是面向用户和以用户身份行事的插件的完整 CRUD 界面。
- 代理 API（`api/routers/agent.py`）向原生插件公开 `AgentService` 意图操作。它始终以代理身份运行，只能提交提案。
- MCP（`mcp_server/`）通过可流式 HTTP 将相同操作公开为工具，并挂载在同一 ASGI 应用的 `/mcp`。
- 网页界面（`ui/`）处理批准和只有人才应修改的设置。

`AgentService` 保存意图逻辑，包括账户匹配、根据账户类型选择配方和宽容金额解析。新的代理操作要先加到这里，再加到两个适配器，最后重新生成合约。

## 写入路径

所有会改动账本的内容都是 `Operation`（`models/operations.py`）：添加、更新或删除交易，开立或关闭账户，设置账户资料，添加指令，对账或批量操作。REST 处理器和配方构建操作，提案流程保存它们。添加操作类型时，需要在 `ledger/edit.py` 中添加模型和编辑。其余由 `Ledger.apply` 完成，详见[写入路径](../concepts/ledgers.md#一次写入如何执行)。

## 代码约定

- 优先使用清晰名称和小函数。注释用来解释不明显的约束，不要复述代码。
- 所有可配置项通过 `pydantic-settings`，环境变量只在设置模块中读取。
- 绝不用字符串格式化构建账本文本，请使用 Beancount 打印器。
- 用于身份和版本的哈希使用 SHA-256。
- 版本号通过 `hatch-vcs` 从 Git 获取，不得硬编码。

## 工具链

Python 3.12 由 `uv` 管理（用 `uv add` 添加依赖），其他主要组件是 Beancount 3、FastAPI、FastMCP、`pydantic-settings` 和 Jinja2。JavaScript 工作区使用 pnpm。通过 `uv run beancount-mcp` 运行服务。

## 部署

`Dockerfile` 用 `docker build -t <tag> --build-arg VERSION=<x> .` 构建镜像。镜像监听 `0.0.0.0:8000`，将账本放在 `/data`，并以用户 ID 1000 运行，所以绑定挂载的数据目录必须可由该用户写入。Compose 文件应与你的部署放在一起，不放入本仓库。
