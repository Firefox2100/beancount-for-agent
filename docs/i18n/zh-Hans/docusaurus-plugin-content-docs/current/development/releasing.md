---
title: 发布
---

发布就是打一个标签。推送 `v1.2.3` 会运行发布工作流，它会构建并以版本 `1.2.3` 发布所有内容。除此之外没有任何东西会启动发布，CI 也不是发布的一部分。

## 发布什么，发到哪里

| 产物 | 去向 | 用户如何获取 |
| --- | --- | --- |
| 服务 | Docker Hub，`firefox2100/beancount-mcp` | `docker pull firefox2100/beancount-mcp:1.2.3` |
| 带收据识别的服务 | 同一仓库，以 `-ocr` 结尾的标签 | `docker pull firefox2100/beancount-mcp:1.2.3-ocr` |
| DeepSeek Harness 插件 | npm，`dsh-beancount` | 由 DSH 从 npm 安装 |
| Claude Code 插件 | 仓库中该标签处 | `claude plugin marketplace add Firefox2100/beancount-for-agent#v1.2.3` |
| Codex 插件 | 仓库中该标签处 | `codex plugin marketplace add Firefox2100/beancount-for-agent --ref v1.2.3` |
| Python 发行包 | 附在 GitHub 发布上 | 供使用 wheel 运行的人 |
| 文档 | GitHub Pages，由 `main` 自行部署 | 网站 |

镜像的标签有 `1.2.3`、`1.2`、`1`（0.x 没有）和 `latest`，识别收据的变体带 `-ocr` 后缀。`1.2.3-rc.1` 这样的预发布版本只有它自己的完整标签，并以 `next` 发布到 npm。

每个包都使用相同的版本号，即使它自己的代码没有变化。插件从自己的文件读取版本，所以必须在打标签之前把版本号写进去。

## 发出一个版本

1. 确认 `CHANGELOG.md` 的 `Unreleased` 部分写清了改动。
2. 运行 `uv run python scripts/release.py 1.2.3`：它把版本写入每个包，把 `Unreleased` 改为带今天日期的 `1.2.3`，并检查两者。它不提交也不打标签。
3. 看一遍改动并提交。
4. 看一下 CI。如果是红的，由你决定：先修，或者照样发布。
5. `git tag v1.2.3 && git push origin v1.2.3`。

随后工作流会检查标签与每个文件中的版本一致、更新日志中有该版本的说明，构建 Python 发行包、npm 包和两个镜像（并启动每个镜像，确认它报告的是标签的版本），然后才发布。无法构建的产物只会让该产物停下；这些检查针对的是“能否发布”，而不是测试。

## CI 与发布相互独立

CI（`ci.yml`）运行测试，检查契约、生成的参考页、版本和文档构建，并构建镜像。它在 `main` 和拉取请求上运行，不发布任何东西。发布工作流既不等待它，也不读取它的结果：CI 变红是你在打标签前看到并权衡的信息，照样打标签是你的决定。

各个发布作业（Docker Hub、npm、GitHub 发布）互不依赖。如果 npm 还没准备好，镜像和发布仍会发出，并且每个作业都可以单独重跑：它会跳过已经存在的内容。要继续一次未完成的发布，请在 Actions 页面针对同一个标签再次运行该工作流。

## 一次性设置

- **Docker Hub。** 添加仓库密钥 `DOCKERHUB_USERNAME` 和 `DOCKERHUB_TOKEN`，该令牌能够推送到 `firefox2100/beancount-mcp`。
- **npm。** 只有已存在的包才能配置受信任发布者，所以第一个版本要在推送标签**之前**手动发布：

  ```bash
  uv run python scripts/release.py 1.0.0          # 写入版本和更新日志，然后提交
  pnpm install --frozen-lockfile
  pnpm --filter dsh-beancount pack --pack-destination /tmp
  npm publish /tmp/dsh-beancount-1.0.0.tgz --access public     # 会要求你登录 npm 并输入一次性验证码
  ```

  然后在 npmjs.com 打开该包的设置，把本仓库和工作流文件 `release.yml`添加为它的受信任发布者。推送标签时，npm 作业发现该版本已经存在就什么也不做，所以会通过；从下一个版本起，打标签即可免令牌发布，并带有来源证明（手动发布没有）。如果先打了标签，npm 作业无法发布（还没有受信任发布者）：它会以警告和作业摘要中的一条说明结束，而不是失败，其他作业照常完成。手动发布，或配置好发布者后重跑该作业即可。运行器需要 npm 11.5.1 或更新版本，工作流会检查这一点。

## 第一次发布之后

把快速入门改为拉取已发布的镜像，而不是自己构建；并在各指南仍显示本地检出的地方加上上面的安装命令。
