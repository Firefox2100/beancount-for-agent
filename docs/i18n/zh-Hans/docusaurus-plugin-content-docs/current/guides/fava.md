---
title: Fava
---

[Fava](https://beancount.github.io/fava/) 是 Beancount 的网页界面。本项目不要求使用 Fava，但它是很好的搭档：Fava 负责阅读、绘图和手工编辑账本，服务则处理代理的提案。

## 与服务并行运行

Fava 读取账本的 `main.beancount`。在 Docker 部署中，可以添加第二个服务，挂载同一数据目录。最小镜像如下：

```dockerfile title="fava/Dockerfile"
FROM python:3.12-slim
RUN pip install --no-cache-dir fava && useradd --create-home --uid 1000 fava
USER fava
EXPOSE 5000
CMD ["fava", "--host", "0.0.0.0", "--port", "5000", "/data/personal/main.beancount"]
```

```yaml title="compose.yaml（添加在服务旁）"
  fava:
    build: ./fava
    restart: unless-stopped
    ports:
      - "127.0.0.1:8422:5000"
    volumes:
      - /home/you/finance/data:/data
```

Fava 会跟随年度或月度布局的 `include` 行，所以只需指定一个 `main.beancount`。Fava 没有登录功能，请只在回环地址上运行，或放在你自己的身份验证之后。Fava 不会自动重新加载。批准变更后，请刷新页面或接受它的重载提示。

## 在 Fava 中编辑

账本是纯文本，可以用 Fava 自带编辑器或任意文本编辑器修改。服务会处理这类外部编辑：

- 每次写入前检查账本版本，提交前再检查一次。
- 如果提案**以你编辑过的分录为目标**（修改或删除），批准时会被拒绝，不会覆盖你的编辑。
- 服务没有写过的内容（注释、手写指令和格式）会尽量保留。

当前的冲突处理很基础：发生冲突时拒绝，不做合并。真正的三方合并尚在计划中。

目前只能在 Fava 中做的事包括：更改账户的**开户日期**、更改账户的**币种**，以及添加操作尚未支持的指令（例如选项或自定义指令）。

## 将收入和负债显示为正数

Fava 使用账本中存储的符号显示账户：费用为正，收入和负债为负。损益表的 *Net Profit* 行只是将两个部分相加，所以如果没有收入，支出会显示为正数，也就是亏损。计算没错，却容易看错。

Fava 有一个选项，可以反转显示收入、负债和权益。在账本主文件顶部附近添加：

```beancount
2010-01-01 custom "fava-option" "invert-income-liabilities-equity" "true"
```

该选项只改变 Fava 的显示方式。账本中的符号和服务的处理都不变。

## 可以看到什么

账户的 `type` 和银行资料会显示为元数据，因为它们就保存在 `open` 行上。试算平表始终合计为零，因为每笔分录都会平衡。资产负债表上的净资产等于资产合计减去负债合计。
