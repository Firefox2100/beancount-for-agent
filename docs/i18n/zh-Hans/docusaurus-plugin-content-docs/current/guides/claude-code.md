---
title: Claude Code
---

`integrations/claude-code` 中的插件为 Claude Code 配置 MCP 连接，并提供账簿说明技能、防护钩子、会话简报，以及只能由用户调用的提案审核命令。插件只包含 Node 脚本和 JSON，在 macOS、Linux 和 Windows 上都只需要 Node 18 或更高版本，不依赖 `curl` 或 `jq`。

## 安装

不需要克隆任何东西。Claude Code 直接从仓库的插件市场安装插件，并保存自己的副本：

```bash
claude plugin marketplace add Firefox2100/beancount-for-agent#v1.1.0
claude plugin install beancount@beancount-mcp --scope local
```

`#v1.1.0` 把插件市场固定到某个发布版本（换成你想要的版本；省略则跟随默认分支）。插件与服务使用相同的版本号，所以请安装与你的服务匹配的那一个。之后要升级到更新的版本：

```bash
claude plugin marketplace add Firefox2100/beancount-for-agent#v1.1.0     # 或者：claude plugin marketplace update beancount-mcp
claude plugin update beancount@beancount-mcp
```

然后运行 `/reload-plugins`。正在开发插件的人可以改为添加本地检出（`claude plugin marketplace add ./`），它会就地加载文件。

`user` 作用域会在所有项目中启用插件；`project` 会把配置写入项目并提交；`local` 则只对你本人和当前项目生效。财务插件适合使用 `local`：财务提示不会混入编程项目，插件选项和令牌也不会进入版本库。

## 配置

插件有三个只需设置一次的选项：

| 选项 | 含义 |
| --- | --- |
| `url` | 服务地址，例如 `http://127.0.0.1:8421`。 |
| `api_token` | 服务令牌。这是敏感选项，保存在设置文件之外。 |
| `approval_token` | 仅当服务启用了 `BEANCOUNT_MCP_APPROVAL_TOKEN` 时才需要。审核命令会用它证明决定来自用户。 |
| `tool_groups` | 向 Claude 提供哪些工具组。默认值 `all` 表示全部；也可以用逗号分隔 `planning`、`statements`、`receipts` 和 `setup`。`core` 始终启用。 |

可在 Claude Code 中运行 `/plugin configure beancount@beancount-mcp`，也可以从终端配置：

```bash
printf '{"url":"http://127.0.0.1:8421","api_token":"<token>"}' \
  | claude plugin configure beancount@beancount-mcp --values-stdin
```

重启 Claude Code，或运行 `/reload-plugins`，然后在 `/mcp` 中确认 `beancount` 已连接。

## 插件提供的功能

- `.mcp.json` 使用令牌连接 `<url>/mcp`。令牌只会交给 MCP 连接和插件钩子，不会进入智能体的 shell。
- `beancount` 技能解释怎样记录和查询财务数据，也介绍账户、复式记账、账户类型、币种、未结项目和余额检查。它会明确告诉模型：所有写入都是提案，模型不能自行批准。
- `hooks/guard.mjs` 在工具调用前运行。若 `Bash`、`Read`、`Write`、`Edit`、`Glob` 或 `Grep` 会接触账簿文件、sidecar、令牌或服务设置，它就会拒绝调用。对于 shell 命令，它检查整条命令；对于文件工具，它只检查目标路径，不检查待写入的内容，因此源代码仍可提到账簿文件。若要保护更多路径，可在 Claude Code 的环境中设置 `BEANCOUNT_MCP_GUARD_PATHS`。macOS 和 Linux 使用 `:` 分隔，Windows 使用 `;`。无法读取输入时，防护钩子会放行调用。
- `hooks/briefing.mjs` 在会话开始时运行。它会概述待处理提案、一周内到期的款项、逾期的定期项目、账簿检查中值得留意的问题、本年度剩余 ISA 额度，以及未来 30 天余额可能跌破零的警告。每一部分都可独立省略；服务不可用时，会话仍会正常开始。
- `analyst` 子智能体只能读取数据。预测明细、纳税年度和债务计划等较长的问题会交给它处理，让主对话保持简洁。它不能记录、修改或批准任何内容。
- 插件通过 `X-Tool-Groups` 请求头发送 `tool_groups` 设置。服务只公开选中的工具，并拒绝调用其余工具；服务不会跨会话保存该状态。`/beancount:tools` 可显示当前工具组。修改配置后运行 `/reload-plugins` 即可生效。工具组与 DSH 插件的开关相对应：DSH 的 *record* 组包含 `core`、`statements` 和 `setup` 中的提案工具，*analysis* 组对应 `planning`。

## 在对话中批准

提出提案后，模型可以用提案 ID 调用 `request_approval`。服务随后会打开 Claude Code 自带的 MCP 输入对话框，显示已保存的确切操作和 `批准此提案` 复选框。只有勾选并选择 **Accept** 才会记录该提案；选择 **Decline**、按 Esc 或给出其他回答，提案都会继续等待。模型只能选择把自己的哪一项待处理提案交给你；问题和操作来自服务，答案来自你。

- 不回答该对话框就不会批准任何内容。模型无法回答它，而 `claude -p`（没有人可问）会取消它。
- 只会为该客户端本可以获批的提案提问，并且你接受时服务会再检查一次。
- 如果你根本不想允许这条路径，请在服务上设置 `BEANCOUNT_MCP_MCP_REQUEST_APPROVAL=false`；下面的命令和网页界面仍然可用。

## 审核提案

以下命令只供你使用，模型无法调用：

| 命令 | 作用 |
| --- | --- |
| `/beancount:pending` | 列出待处理提案及其准确分录。 |
| `/beancount:approve LEDGER ID` | 批准一项提案。 |
| `/beancount:reject LEDGER ID [REASON]` | 拒绝一项提案，可附原因。 |
| `/beancount:due` | 显示未来两周内到期的账单。 |
| `/beancount:receipt LEDGER FILE [TRANSACTION]` | 保存本机收据文件；若指定交易，则同时建立关联。 |
| `/beancount:remove-receipt LEDGER PATH` | 移除未被任何分录引用的收据。文件会进入账簿的回收目录。 |
| `/beancount:tools` | 显示已启用的工具组及修改方法。 |

这些命令会运行插件内的 `scripts/review.mjs`，并以你的身份调用 REST API。脚本刻意没有放进插件的 `bin/` 目录，因为 Claude Code 会把该目录加入智能体的 `PATH`。你也可以改用[网页界面](web-interface.md)。

## 从终端设置银行资料

你在聊天中输入的内容对智能体可见，因此银行资料应在聊天之外设置：

```bash
export BEANCOUNT_MCP_URL=http://127.0.0.1:8421
export BEANCOUNT_MCP_TOKEN_FILE=~/finance/service/.env      # 也可直接导出令牌
S=<repository>/integrations/claude-code/scripts/review.mjs
node "$S" details personal Assets:Barclays:Current bank_name=Barclays sort_code="20 12 34"
node "$S" details personal Assets:Barclays:Current          # 完整显示全部资料
node "$S" details personal Assets:Barclays:Current -iban    # 清除字段
```

令牌文件既可以只含令牌，也可以是服务自己的环境文件；脚本会从中读取 `BEANCOUNT_MCP_AUTH_TOKEN=`。

## 补充说明

- 插件直接从仓库目录读取，因此修改会在下次会话开始或运行 `/reload-plugins` 后生效。
- 钩子和命令都是 shell 字符串，Windows 会通过 `cmd.exe` 运行。这里的命令都以 `node "…"` 开头，可在 `cmd.exe`、PowerShell、Git Bash 和 POSIX shell 中执行。裸 `.sh` 脚本则无法直接在 Windows 上运行。
- 工具名称和 schema 是插件依赖的契约。详见[集成开发](../development/integrations.md)。
