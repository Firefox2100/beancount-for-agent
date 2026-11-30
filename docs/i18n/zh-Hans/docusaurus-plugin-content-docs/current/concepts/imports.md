---
title: 导入银行对账单
---

逐笔手工录入交易很难扩展。导入功能会将银行对账单文件转成一份提案，由你像审核其他变更一样批准。

## 流程

1. **你上传**对账单。在网页界面中进入对应账本的“对账单”页，并选择所属账户。只有人能上传或删除，因为文件是唯一个还没经过批准关口的输入。服务只保存解析后的对账单，不保存原文件。
2. **代理读取**。`list_imports` 和 `get_import` 会显示编号后的各行。每行都标为 `new`、`imported`（账本已有该银行 ID）或 `possible duplicate`（该账户上有一笔手工录入的交易，金额相同且日期在两天内）。
3. **代理提案**。`propose_import` 为每个行接收一个账户（`categories`，其余行可用 `default_account`），并将所有新行合并成一份批量提案。`skip` 排除指定行，`include` 可以强制加入可能重复的行，`assert_balance` 还会在对账单结束后一天添加期末余额断言。
4. **你批准**收件箱中的批量提案，其中会显示每条分录。每笔导入交易都会将银行 ID 存为 `bank-ref` 元数据，因此重复上传同一文件时，所有已有项都能被识别。

上传时，服务会将文件与目标账户对比。如果币种不匹配，文件中的账号或 IBAN 与已记录值不同，或期初余额加上所有行不等于期末余额，它会发出警告。

代理也可以从 PDF 或照片读取对账单，并保留各行供核对使用。详见[与银行对账单核对](reconciliation.md)。

## 文件格式

| 格式 | ID | 说明 |
| --- | --- | --- |
| OFX 和 QFX | `ofx` | 银行和信用卡对账单，支持较旧的 SGML 形式和 XML。不支持投资对账单。 |
| ISO 20022 camt.053 | `camt053` | 只读取已入账分录。camt.052 报告以相同方式读取。声明 DTD 的文件会被拒绝。 |
| SWIFT MT940 | `mt940` | 使用起息日作为行日期。 |

金额从账户持有人的角度记录符号：流入为正数，流出为负数。一个文件如果包含多份对账单，会成为多个导入项。

CSV 没有统一标准，所以项目不内置 CSV 读取器。如果银行不提供上述任何格式，需要为它编写导入器。

## 编写导入器

导入器是一个小型 Python 类，由运行服务的管理员安装，绝不由代理安装。它只读取字节并返回对账单，不会看到账本。因此，输出和其他内容一样需要审核和批准。

```python
import datetime as dt
from decimal import Decimal

from beancount_mcp.imports.base import ImportFailed, Importer
from beancount_mcp.models.imports import Statement, StatementLine


class AcmeCsv(Importer):
    id = "acme-csv"
    title = "Acme Bank CSV"

    def identify(self, filename: str, data: bytes) -> bool:
        return data.startswith(b"Date,Description,Amount")

    def parse(self, data: bytes) -> list[Statement]:
        lines = []
        for row in data.decode().splitlines()[1:]:
            day, description, amount = row.split(",")
            lines.append(StatementLine(date=dt.date.fromisoformat(day), description=description, amount=Decimal(amount)))
        if not lines:
            raise ImportFailed("the file has no transactions")
        return [Statement(format=self.id, currency="GBP", lines=lines)]


def register(registry):
    registry.register(AcmeCsv())
```

在包的 `pyproject.toml` 中，将 `register` 作为 `beancount_mcp.importers` 组的入口点公开：

```toml
[project.entry-points."beancount_mcp.importers"]
acme = "acme_importer:register"
```

`identify` 必须运行很快，且不能抛出异常。`parse` 用人可以采取行动的原因抛出 `ImportFailed`。如果银行为某行提供了 ID，请将它放入 `reference`，这是保证重复上传安全的关键。对账单还可以带期初和期末余额，用于余额检查。

插件的 `identify` 或 `parse` 错误会报告给上传文件的人，但不会阻止服务。以后可能会有一个用于共享导入器的注册表。
