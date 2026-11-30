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
