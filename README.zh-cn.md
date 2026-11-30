<div align="center">
  <img src="docs/static/img/brand-mark.svg" alt="面向智能体的 Beancount" width="88" height="88">
  <h1>面向智能体的 Beancount</h1>
  <p>让 AI 智能体使用实用的财务工具，但不能直接编辑你的账簿。</p>
  <p><a href="README.md">English</a> · <a href="https://firefox2100.github.io/beancount-for-agent/zh-Hans/">中文文档</a></p>
</div>

[![Quality gate status](https://sonarcloud.io/api/project_badges/measure?project=Firefox2100_beancount-for-agent&metric=alert_status)](https://sonarcloud.io/summary/new_code?id=Firefox2100_beancount-for-agent) [![Reliability Rating](https://sonarcloud.io/api/project_badges/measure?project=Firefox2100_beancount-for-agent&metric=reliability_rating)](https://sonarcloud.io/summary/new_code?id=Firefox2100_beancount-for-agent) [![Security Rating](https://sonarcloud.io/api/project_badges/measure?project=Firefox2100_beancount-for-agent&metric=security_rating)](https://sonarcloud.io/summary/new_code?id=Firefox2100_beancount-for-agent)

Beancount for agents 是一套自托管服务和集成，让 AI 智能体通过受控操作使用 [Beancount](https://beancount.github.io/) 账簿。智能体可以通过专用操作记录支出、核对账户或偿还信用卡。服务会把请求转换为 Beancount 分录，完成验证，再把准确结果交给你审核。

账簿始终是普通的 Beancount 文本。你仍然可以用其他工具打开、纳入版本管理、手工编辑或随时迁移。

> [!IMPORTANT]
> 项目仍在发展，但处理的是财务记录。请保留确认能够恢复的备份，并先用临时账簿试用。参考估值、预测和税务摘要都是估算结果，不能作为转账指令，也不构成专业建议。

## 为什么使用它？

- 智能体只表达财务意图，不接触原始文件。API 和 MCP 工具都不提供任意账簿读写能力。
- 默认情况下，智能体的写入只是提案。用户先核对准确分录，再决定是否批准。
- 每次变更都会在替换账簿文件前完成解析、入账和验证。失败的变更不会触碰原账簿。
- REST、MCP 和原生集成共用同一个异步服务层，不会因客户端不同而采用两套规则。
- 支持多账簿、多币种、多种账户类型和三种文件布局。
- 账户可以提供适合日常任务的小型配方，包括支出、收入、转账、信用卡账单、贷款还款、发票和证券交易。

## 仓库中有什么？

| 组件 | 用途 |
| --- | --- |
| FastAPI 服务 | 完整 REST API、网页界面和人工审批流程。 |
| FastMCP 端点 | 面向支持流式 HTTP MCP 的智能体，提供经过筛选的工具。 |
| 智能体 HTTP API | 通过 HTTP 提供相同的智能体操作，供原生 Harness 插件调用。 |
| 网页界面 | 创建账簿、审核提案、查看账户和管理仅限用户修改的设置。 |
| 集成 | 为 Codex、Claude Code 和 DeepSeek Harness 提供原生或打包支持。 |
| 文档站点 | 包含概念说明、部署指南、完整示例和自动生成的 API 参考。 |

每次写入都经过同一条路径：

```text
智能体或插件
     │
     ▼
REST API / MCP 工具
     │
     ▼
服务层 -> 提案与人工审核
     │
     ▼
Beancount 解析、入账和验证
     │
     ▼
原子写入账簿
```

## 使用 Docker 快速开始

服务镜像发布在 Docker Hub 的 [`firefox2100/beancount-mcp`](https://hub.docker.com/r/firefox2100/beancount-mcp)。

### 1. 拉取镜像

```bash
docker pull firefox2100/beancount-mcp:latest
```

正式部署时，建议把 `latest` 换成具体版本号。以 `-ocr` 结尾的镜像标签包含收据和扫描文档读取功能。如需修改镜像，也可以使用仓库中的 `Dockerfile` 自行构建。

### 2. 准备数据目录和配置

```bash
mkdir -p ~/finance/data ~/finance/service
openssl rand -hex 24
```

把生成的值保存到 `~/finance/service/.env`：

```dotenv
BEANCOUNT_MCP_AUTH_TOKEN=替换为刚才生成的令牌
BEANCOUNT_MCP_MCP_ENABLED=true
BEANCOUNT_MCP_LAYOUT=yearly
BEANCOUNT_MCP_AGENT_APPROVAL_REQUIRED=true
```

运行 `chmod 600 ~/finance/service/.env` 保护该文件。令牌只能保存在服务和客户端的凭据存储中，不能出现在智能体的提示、shell 环境或它能够读取的文件里。

### 3. 启动服务

创建 `~/finance/service/compose.yaml`，并把 `/home/you` 换成你的主目录：

```yaml
services:
  beancount-mcp:
    image: firefox2100/beancount-mcp:latest
    restart: unless-stopped
    env_file: .env
    ports:
      - "127.0.0.1:8421:8000"
    volumes:
      - /home/you/finance/data:/data
```

容器以 uid `1000` 运行，因此挂载的数据目录必须允许该用户写入。

```bash
cd ~/finance/service
docker compose up -d
```

打开 `http://127.0.0.1:8421/ui/`，使用令牌登录。服务初次启动时没有账簿；你可以在网页界面中创建，也可以把符合布局要求的现有账簿目录复制到 `~/finance/data`。

端口刻意只绑定到本机回环地址。若要让其他机器访问，请在服务前配置 TLS 和适当的访问控制。

完整步骤参见中文文档中的[快速上手](docs/i18n/zh-Hans/docusaurus-plugin-content-docs/current/getting-started/quickstart.md)、[第一本账簿](docs/i18n/zh-Hans/docusaurus-plugin-content-docs/current/getting-started/first-ledger.md)和[备份与升级](docs/i18n/zh-Hans/docusaurus-plugin-content-docs/current/getting-started/backup-and-upgrade.md)。

## 从源码运行

需要 Python 3.12 和 [uv](https://docs.astral.sh/uv/)：

```bash
git clone https://github.com/Firefox2100/beancount-for-agent.git
cd beancount-for-agent
uv sync
cp .env.example .env
# 编辑 .env，至少设置 BEANCOUNT_MCP_AUTH_TOKEN。
uv run beancount-mcp
```

默认地址是 `http://127.0.0.1:8000`。只有设置 `BEANCOUNT_MCP_MCP_ENABLED=true` 后才会启用 MCP。认证、MCP 可选 OIDC、工具组、收据 OCR 和参考汇率等设置见[配置参考](docs/i18n/zh-Hans/docusaurus-plugin-content-docs/current/getting-started/configuration.md)。

## 连接智能体

- [Codex](docs/i18n/zh-Hans/docusaurus-plugin-content-docs/current/guides/codex.md) 使用打包插件，并可通过服务的 MCP 询问流程让用户批准变更。
- [Claude Code](docs/i18n/zh-Hans/docusaurus-plugin-content-docs/current/guides/claude-code.md) 提供 MCP 连接、账簿防护、会话简报和审核命令。
- [DeepSeek Harness](docs/i18n/zh-Hans/docusaurus-plugin-content-docs/current/guides/deepseek-harness.md) 使用原生工具，在会话中保存当前账簿，并在 Harness 内提供审批界面。
- [其他 MCP 客户端](docs/i18n/zh-Hans/docusaurus-plugin-content-docs/current/guides/other-agents.md)可以连接 `/mcp` 上的流式 HTTP 端点。

Bearer 令牌只代表调用方可以使用服务，并不是审批凭据。除非你明确关闭这道边界，智能体提案仍需用户单独决定。

## 文档

在线文档位于 [firefox2100.github.io/beancount-for-agent](https://firefox2100.github.io/beancount-for-agent/zh-Hans/)，提供英语和简体中文版本。

本地预览需要 Node.js 20 或更高版本以及 pnpm 12：

```bash
pnpm install
pnpm --filter beancount-mcp-docs start
```

构建两个语言版本：

```bash
pnpm --filter beancount-mcp-docs build
```

## 开发

Python 软件包使用 `uv`；集成和文档组成 pnpm 工作区。

```bash
uv sync
uv run pytest

pnpm install
pnpm test
```

生成的 REST 和 MCP 契约位于 `integrations/contract/`。修改路由、工具或 schema 后，需要重新生成契约和参考文档：

```bash
uv run python scripts/export_contract.py
uv run python scripts/generate_docs.py
```

代码入口：

- [`src/beancount_mcp/`](src/beancount_mcp/) 包含服务、领域模型、账簿引擎、API 和网页界面。
- [`integrations/`](integrations/) 包含共享 JavaScript 客户端和 Harness 集成。
- [`docs/`](docs/) 包含 Docusaurus 站点和翻译。
- [`tests/`](tests/) 包含单元测试和集成测试。
- [`AGENTS.md`](AGENTS.md) 说明贡献者和编码智能体必须遵守的架构约束。

欢迎通过 [GitHub Issues](https://github.com/Firefox2100/beancount-for-agent/issues) 报告问题或提交 Pull Request。行为变更应配套测试，并同步更新生成的契约和参考页面。

## 安全与隐私

- 除非你确实希望智能体提案立即应用，否则请保留 `BEANCOUNT_MCP_AGENT_APPROVAL_REQUIRED=true`。
- 服务应留在可信的本机回环地址；对外提供时必须配置 TLS 和访问控制。
- Bearer 令牌、银行资料和账簿文件都应放在智能体无法接触的位置。
- 升级前应备份完整账簿目录，包括其中的 `.sidecar` 数据。
- 若发现疑似漏洞，请私下联系仓库所有者，不要在公开 Issue 中发布利用细节。

使用真实财务数据前，请阅读完整的[安全模型](docs/i18n/zh-Hans/docusaurus-plugin-content-docs/current/concepts/security.md)。

## 项目状态

服务和集成已经可以使用并有测试覆盖，但项目仍在演进。稳定版本发布前，API、MCP 工具名称和插件兼容范围都可能变化。DeepSeek Harness 本身也处于公开测试阶段，补丁版本之间可能不兼容。

本项目独立开发，与 Beancount 或 Fava 项目没有隶属、合作或认可关系。

## 许可证

专门为本项目编写的代码采用 **GNU 通用公共许可证第 2 版或任何后续版本**（`GPL-2.0-or-later`）。Beancount 本身仅采用 GPL 第 2 版。因此，本项目中任何被视为 Beancount 衍生作品的部分仍须采用 **仅 GPL 第 2 版**（`GPL-2.0-only`）。

[`LICENSE`](LICENSE) 提供 GPL 第 2 版完整文本。随项目提供的第三方材料保留各自的许可证声明。本软件不提供任何担保；分发修改版本前，请确认适用于相关文件的许可条款。
