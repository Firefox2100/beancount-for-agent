---
title: 测试
---

## Python

```bash
uv run pytest
```

测试位于 `tests/` 下，该目录本身不是包，并按类型分为：

- `tests/unit_test/`：不使用 HTTP 的纯逻辑测试，包括模型、渲染、布局、配置、配方辅助函数、视图、资料和解析。
- `tests/integration_test/`：使用真实**临时**账本测试 API、代理 API、MCP 工具和网页界面。该目录是一个包，因为其中有共享辅助代码。

绝不得使用真实账本进行测试。共享 fixture 放在它所服务层级的 `conftest.py` 中，辅助模块放在旁边，不从 `conftest` 导入。测试通过 FastAPI 测试客户端使用 `httpx2`（`httpx` 的替代品），工具层使用 `fastmcp` 的 MCP 客户端。

新行为必须在所在层有测试。新网页需要在 `test_ui.py` 中增加用例；新配方需要覆盖各种宽容输入路径，并检查操作后账本仍然健康。

## 翻译网页界面

模板中的界面文字先用英语编写，并以 `{% trans %}` 或 `_()` 标记。Python 代码使用 `gettext_` 和 `ngettext_`；`_N` 只把词语登记到翻译目录，不会在原位置翻译。每种语言的 gettext 目录位于 `src/beancount_mcp/ui/locale/<language>/LC_MESSAGES/messages.po`。Babel 是开发依赖；服务运行时读取已经编译并提交到仓库的 `messages.mo`。

```bash
uv run python scripts/i18n.py extract   # 查找字符串并更新所有语言的 .po
uv run python scripts/i18n.py compile   # 生成 .mo
uv run python scripts/i18n.py check     # .mo 过期或有字符串未翻译时失败
```

服务写给用户看的文字，例如检查结果、预测备注和税务提示，使用 `beancount_mcp/messages.py` 中的 `say`：`say("%(n)s transaction(s) are flagged as pending", n=3)`。API 和智能体始终收到英语；同时，`say` 会保留模板和值，网页界面可以再次查找并翻译模板。因此，翻译不会改变模型看到的内容或工具 schema。模板必须是带命名字段（如 `%(value)s`）的字面字符串；字面百分号写作 `%%`。数字、日期和账户名应作为值传入，不要拼进模板。税率文件的 `unverified` 列表等数据文件文字通过 `messages.static` 注册，也会被提取命令收集。

测试会运行翻译检查，所以新增字符串时必须在同一次变更中补上翻译。添加语言时，请同时修改 `scripts/i18n.py` 和 `ui/i18n.py` 中的 `LANGUAGES`，然后执行提取和翻译。

## 生成文件也有测试

两组生成内容会检查是否过期：

```bash
uv run python scripts/export_contract.py --check   # integrations/contract/
uv run python scripts/generate_docs.py --check     # docs/docs/reference/
```

合约检查也会在 `pytest` 中运行。如果需要重新生成，请不带 `--check` 执行脚本，并提交结果。

## JavaScript

```bash
pnpm install
pnpm test
```

该命令会运行 `integrations/` 中每个包的测试：

- `client`：使用模拟 fetch 测试共享 REST 客户端。
- `claude-code`：使用模拟 HTTP 服务测试插件脚本和钩子。技能会与合约比对：它提及的每个工具必须存在，也必须提及所有写工具。
- `dsh`：使用模拟服务测试 DeepSeek Harness 插件的状态、防护、工具、路由和服务包装。无需安装 DSH。

## 将 DSH 插件与 DSH 联调

单元测试无法证明插件能在宿主中加载。`integrations/dsh/scripts/dev.sh` 会在独立端口运行开发配置 `beancount-dev`。请将其 `beancount` 设置指向专供测试的临时服务，绝不要指向真实账本。重新构建 `lib/` 后会热重载；修改 manifest 后需要重启。

## 文档

```bash
cd docs
pnpm build
```

链接断开会让构建失败。`reference/` 页面的生成来源详见[集成](integrations.md)。
