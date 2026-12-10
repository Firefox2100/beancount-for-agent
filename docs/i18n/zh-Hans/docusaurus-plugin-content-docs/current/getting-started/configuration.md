---
title: 配置
---

设置由 `pydantic-settings` 读取。所有变量都以 `BEANCOUNT_MCP_` 开头。真实环境变量的优先级高于 env 文件。

## 设置项

| 变量 | 默认值 | 含义 |
| --- | --- | --- |
| `BEANCOUNT_MCP_DATA_DIR` | `data` | 存放所有账本的目录。每本账位于 `<data_dir>/<ledger id>/`。Docker 镜像中的路径是 `/data`。 |
| `BEANCOUNT_MCP_LAYOUT` | `yearly` | **新建**账本的文件布局：`single`、`yearly` 或 `monthly`。详见[账本](../concepts/ledgers.md)。 |
| `BEANCOUNT_MCP_HOST` | `127.0.0.1` | 监听地址。Docker 镜像中设为 `0.0.0.0`。 |
| `BEANCOUNT_MCP_PORT` | `8000` | 监听端口。 |
| `BEANCOUNT_MCP_MCP_ENABLED` | `false` | 在 `/mcp` 提供 MCP 端点。 |
| `BEANCOUNT_MCP_MCP_REQUEST_APPROVAL` | `true` | 提供 `request_approval` 工具：能询问用户的 MCP 客户端（征求）可在用户明确同意后提交智能体自己的提案。如果你不信任客户端会把问题展示给人，请关闭它；此后批准只能在网页界面或插件中进行。 |
| `BEANCOUNT_MCP_MCP_TOOL_GROUPS` | `all` | 需要注册的 MCP 工具组，用逗号分隔：`core`、`planning`、`statements`、`receipts`、`setup`。小型本地模型面对四十个工具时容易选错，适合使用较小的工具集。仅 `core` 就足以记录和查询财务数据。 |
| `BEANCOUNT_MCP_MCP_RAW_TRANSACTIONS` | `false` | 额外公开接受原始分录的工具。默认关闭，因为配方更安全。 |
| `BEANCOUNT_MCP_AGENT_APPROVAL_REQUIRED` | `true` | 代理变更等待批准。设为 `false` 后会立即应用，并记录为已批准。 |
| `BEANCOUNT_MCP_IMPORT_MAX_BYTES` | `5000000` | 可上传银行对账单的最大字节数。 |
| `BEANCOUNT_MCP_RECEIPTS_MAX_BYTES` | `15000000` | 可上传收据的最大字节数。 |
| `BEANCOUNT_MCP_RECEIPTS_OCR_ENABLED` | `false` | 允许代理以文本形式读取收据，包括 PDF 自带的文本，以及对图片和扫描页的 OCR。需要安装 `receipts` 和 `ocr` 扩展。关闭时，代理没有收据工具，也不会被告知收据功能的存在。 |
| `BEANCOUNT_MCP_RECEIPTS_AGENT_IMAGES` | `false` | 同时允许代理查看收据图片。该选项与 OCR 分开，因为将图片发送给托管模型是另一项隐私决定。 |
| `BEANCOUNT_MCP_RECEIPTS_OCR_BACKEND` | `rapidocr` | 读取图片的 OCR 后端。插件可以添加其他后端。 |
| `BEANCOUNT_MCP_RECEIPTS_MAX_PAGES` | `10` | 最多读取的 PDF 页数。 |
| `BEANCOUNT_MCP_REFERENCE_RATES_ENABLED` | `false` | 开启来自 Frankfurter 的估算参考价值，仅供读取。这些数值永远不会用于生成账本分录。 |
| `BEANCOUNT_MCP_REFERENCE_RATES_URL` | `https://api.frankfurter.dev/v2` | Frankfurter v2 根地址，也可以指向自托管实例。 |
| `BEANCOUNT_MCP_REFERENCE_RATES_FRESH_HOURS` | `24` | 已获取汇率的新鲜期，单位为小时。 |
| `BEANCOUNT_MCP_REFERENCE_RATES_STALE_HOURS` | `12` | “使用旧数据并后台刷新”的额外宽限期，单位为小时。 |
| `BEANCOUNT_MCP_AUTH_TOKEN` | 无 | 保护整个服务的不记名令牌。空值表示**不使用身份验证**。 |
| `BEANCOUNT_MCP_APPROVAL_TOKEN` | 无 | 设置后，服务只在 `X-Approval-Token` 携带该令牌时接受 `X-Actor: user`，因此仅持有 Bearer 令牌的宿主无法冒充你。可信的本机回环环境可以留空。 |
| `BEANCOUNT_MCP_OIDC_ENABLED` | `false` | 用通用的上游 OIDC 提供方保护 MCP。REST 和网页界面继续使用 `AUTH_TOKEN`。 |
| `BEANCOUNT_MCP_PUBLIC_URL` | 无 | 服务对外可访问的源地址，用于 OAuth 元数据，不含 `/mcp`。启用 OIDC 时必填。 |
| `BEANCOUNT_MCP_OIDC_CONFIG_URL` | 无 | 上游的 `/.well-known/openid-configuration` 地址。 |
| `BEANCOUNT_MCP_OIDC_CLIENT_ID` | 无 | 在上游提供方为本服务注册的 OAuth 客户端。 |
| `BEANCOUNT_MCP_OIDC_CLIENT_SECRET` | 无 | OAuth 客户端密钥。请放在 secrets 目录里。 |
| `BEANCOUNT_MCP_OIDC_AUDIENCE` | 无 | 期望的上游访问令牌受众。除非选择验证 ID 令牌，否则必填。 |
| `BEANCOUNT_MCP_OIDC_VERIFY_ID_TOKEN` | `false` | 验证已签名的 OIDC ID 令牌，而不是不透明的访问令牌。其受众是客户端 ID。 |
| `BEANCOUNT_MCP_OIDC_REQUIRED_SCOPES` | `["openid","profile"]` | OAuth 代理请求并要求的范围，JSON 列表。 |
| `BEANCOUNT_MCP_OIDC_IDENTITY_CLAIM` | `sub` | 用来识别唯一被允许用户的、已验证的顶层声明。 |
| `BEANCOUNT_MCP_OIDC_IDENTITY_VALUE` | 无 | `OIDC_IDENTITY_CLAIM` 的确切允许值。启用 OIDC 时必填，并按机密处理。 |
| `BEANCOUNT_MCP_OIDC_SIGNING_KEY` | 无 | FastMCP 签发的 MCP 令牌可选的独立密钥；不设置则由客户端密钥派生。 |

布尔值接受 `true` 和 `false`。只有在可信任的本机回环网络上，才应该不设置 `AUTH_TOKEN`。

## Env 文件

从源码运行时，设置也会从 env 文件读取。默认使用当前工作目录中的 `.env`，也可以通过 `BEANCOUNT_MCP_ENV_FILE` 指定路径。仓库里的 `.env.example` 列出了所有变量。`.env` 已加入 Git 忽略列表。

## 从目录读取密钥

使用 Docker secrets 时，将 `BEANCOUNT_MCP_SECRETS_DIR` 指向密钥目录。与设置同名的文件（例如 `BEANCOUNT_MCP_AUTH_TOKEN`）会提供其值，从而避免将令牌放入环境变量。

## 运行模式

| 需求 | 设置 |
| --- | --- |
| 代理通过 MCP 连接 | `MCP_ENABLED=true` |
| 只使用直接调用 HTTP API 的宿主插件 | `MCP_ENABLED=false`。REST API 和代理端点仍会运行。 |
| 代理无需审核即可提交（不建议） | `AGENT_APPROVAL_REQUIRED=false` |

服务不提供 stdio 传输。它是一个长期运行的进程，因此批准流程、网页界面和 API 都能在 MCP 端点后持续可用。

## 每本账的布局是固定的

配置的布局只在创建账本时使用。打开现有账本时，三种支持的布局都可接受；对已有账本而言，边车数据中记录的布局才是权威值。目前不支持在创建后更换布局。

OIDC 仅用于 Codex 集成：默认关闭，而身份提供方要求服务通过 HTTPS 提供，所以只应在 TLS 之后启用。OIDC 模式同样需要 `AUTH_TOKEN`，因为 OAuth 保护 MCP，而不记名令牌继续保护 REST 和网页界面。
