---
title: DeepSeek Harness
---

`integrations/dsh` 中的 `dsh-beancount` 插件提供完整的原生集成。它注册原生工具，直接调用服务的[智能体 API](../reference/agent-api.md)，不需要配置 MCP 服务器。DeepSeek Harness（DSH）插件本身就是客户端，因此可以在会话中保存当前账簿，按需隐藏工具，并把审批流程放进 Harness。

:::caution DSH 仍处于公开测试阶段
DSH 的补丁版本之间可能出现不兼容。插件接受 `>=0.3.0-rc.1 <0.3.1-0`，开发基准为 `0.3.0-rc.1`。上界选用 0.3.1 的最早预发布版本，因此不会误纳入下一补丁线的 alpha 版本。版本范围只表示可以安装，不代表每个版本都经过测试。`0.3.0-rc.1` 已通过插件测试；0.2.2 线不再覆盖，因为 DSH 0.2.3 移除了插件原先使用的逐步工具条件，完整列表位于 `integrations/dsh/scripts/dsh-compat.mjs`。
:::

## 安装

把软件包安装到一个 DSH 配置中，然后重启该配置。清单变化需要重启，重新构建 `lib/` 则不需要：

```bash
dsh plugin --profile <profile> add /path/to/beancount-for-agent/integrations/dsh
```

随后打开 **Settings > Beancount**。

## 设置

DSH 设置菜单中的 Beancount 标签页包含：

| 设置 | 含义 |
| --- | --- |
| 服务地址 | 服务监听地址，例如 `http://127.0.0.1:8421`。 |
| 令牌凭据名称 | 保存令牌的凭据名称，默认为 `BEANCOUNT_MCP_AUTH_TOKEN`。 |
| 服务令牌 | 只能写入。它保存在 DSH 的凭据存储中，不进入配置文件。状态行只说明是否已保存以及来源，绝不会显示令牌。 |
| 批准令牌 | 只能写入。仅当服务启用了 `BEANCOUNT_MCP_APPROVAL_TOKEN` 时才需要。页面和卡片代表你批准提案，因此也会携带此令牌。 |
| 请求超时 | 单次请求的超时时间，单位为毫秒。 |
| 防护 | 当助手的文件或 shell 工具会接触账簿文件或凭据时拒绝调用。默认开启。 |
| 额外保护路径 | 每行一个，例如账簿所在目录。 |

**Test the connection** 会检查服务是否响应、令牌是否有效，并列出可用账簿。

## 右侧停靠页

打开右侧停靠栏的指南并选择 **Beancount**。页面会在打开、每轮对话结束、切换账簿或更改工具组时刷新。尚未发送的输入会在刷新后保留。

- 计划标签页显示债务偿还计划（可调整每月预算和策略）、投资持仓及年化回报，以及未来 90 天的预测。每部分会独立处理错误；即使没有债务或历史数据不足，其余内容仍会显示。
- 概览包含账簿切换器、工具组开关和开放账户。账户按资产、负债、权益、收入和支出分组，并显示各自余额。
- 审批标签页显示待处理提案、准确分录和提案人。批准或拒绝前可以添加备注。这里会列出所有待处理提案，包括其他会话或智能体提交的内容。

这些调用由 DSH 宿主以你的身份发出，并使用已保存的令牌。调用不会进入对话，模型也看不到它们。

## 在对话中批准

提案也可以在原对话中批准。模型提交变更后可调用 `finance_review`，DSH 随即在对话里显示一张卡片，列出准确分录和两个选项，模型会等待你的回答。整张卡片的内容由插件固定，包括问题、按钮、标题、表格列名、操作用语和结束语。插件会根据模型指定的语言，从 DSH 自带的八种语言中选择显示语言，因此提交提案的智能体无法改写审批提示。模型可以补充一句简短说明，卡片会明确标注这是助手的话。你的选择会通过与停靠页相同的服务调用，以你的身份记录。

卡片使用 DSH 自带的提问组件，不需要额外权限，插件也不必为此另写 UI。停靠页仍用于查看所有待处理内容、其他会话的提案，以及批量审批。

## 会话保存当前账簿

每个对话只操作一个账簿，当前选择保存在会话中。模型用 `finance_use_ledger` 切换；你可以在概览标签页或用 `/finance ledger <id>` 切换。工具参数中不会出现账簿。若存在多个账簿但尚未选择，工具会明确要求模型先选一个。

## 工具

所有工具都以 `finance_` 开头。读取工具始终可用，其余工具按组在每个会话中开关。

| 始终启用 | `record` 组（默认启用） | `analysis` 组（默认关闭） |
| --- | --- | --- |
| `finance_overview`、`finance_preferences`、`finance_ledgers`、`finance_use_ledger`、`finance_create_ledger`、`finance_account_types`、`finance_accounts`、`finance_balances`、`finance_transactions`、`finance_proposals`、`finance_receipt`、`finance_review` | `finance_expense`、`finance_income`、`finance_transfer`、`finance_batch`、`finance_reconcile`、`finance_recipes`、`finance_recipe`、`finance_open_account`、`finance_close_account`、`finance_amend`、`finance_delete`、`finance_withdraw`、`finance_statements`、`finance_import`、`finance_record_recurring`、`finance_preview_recipe`、`finance_propose_setup`、`finance_submit_statement`、`finance_propose_reconciliation` | `finance_setup`、`finance_goals`、`finance_checks`、`finance_budgets`、`finance_report`、`finance_breakdown`、`finance_forecast`、`finance_debt_plan`、`finance_holdings`、`finance_patterns`、`finance_tax`、`finance_calculate`、`finance_position`、`finance_open_items`、`finance_due`、`finance_credit_pools`、`finance_recurring` |

每次对话应先调用 `finance_overview`。一次简短读取即可获得当前账簿、按类型归类的账户、近期到期款项、预算进度、值得留意的问题和待审批内容，最后还会附上长期规则和账户的其他名称。`finance_preferences` 可以在记账前单独读取这些信息。助手要保存长期规则或其他名称时，会用 `finance_propose_setup` 提交 `preference` 或 `aliases` 项目。若部署不具备某项能力，例如收据功能，对应工具就不会出现；概览标签页也只列出本次对话确实可调用的功能。

工具不能自行批准变更。只有 `finance_review` 能在你回答卡片后结束提案的等待状态；其他写入都会创建提案，并告知模型正在等待你的决定。工具组变化时，DSH 会在对话中记录新增或移除了哪些工具。

可在概览标签页切换工具组，也可以运行 `/finance tools <record|analysis> <on|off>`。`/finance status` 显示当前账簿和工具组。

## 防护

调用前策略会拒绝会接触账簿文件、sidecar、DSH 凭据存储、服务环境变量或额外保护路径的 shell 和文件工具。它把参数当作路径检查，而不是搜索文字。提交信息或备注中提到账簿格式不会被拦截，真正打开相应路径才会。受保护目录中的所有内容都会被覆盖，但名称前缀相同的其他目录不会。比较前会解析路径中的 `~` 和 `$HOME`。被拒绝时，回复会提示模型改用财务工具。

## 技能

内置的 `finance` 技能面向不熟悉 Beancount 的模型，介绍账户与复式记账、账户类型、币种、未结项目、余额检查，以及何时应询问用户而不是猜测。它还明确要求模型绝不能索取完整银行卡号。

## 语言

停靠页和设置页支持 DSH 提供的全部八种语言：德语、英语、西班牙语、法语、日语、葡萄牙语、俄语和中文，并跟随 Harness 的语言偏好。插件列表中的名称和说明也有翻译，并附预览图。若存在 `docs/DETAIL.md`，DSH 会显示该文件，否则回退到 `README.md`。

## 使用本地模型

完整工具 schema 大约占三千个 token，多数本地模型都能处理。工具组可以进一步缩小上下文。工具说明会要求模型读取当前状态，因为小模型可能会误用对话中较早的结果。

## 开发

参见[集成开发](../development/integrations.md)。
