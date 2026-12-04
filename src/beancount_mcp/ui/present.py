"""Turn a stored operation into something a person can check before approving it."""

import datetime as dt
from dataclasses import dataclass, field

from beancount_mcp.models import Operation


@dataclass
class Block:
    title: str
    postings: list[tuple[str, str]] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)
    receipt: str | None = None


def grouped(value) -> str:
    """A decimal written with commas between thousands (`-1,234,567.80`), digits otherwise as given.

    Works on the text, so no precision is lost to a float.
    """
    text = str(value)
    sign, digits = (text[0], text[1:]) if text[:1] in ("+", "-") else ("", text)
    whole, point, fraction = digits.partition(".")
    if not whole.isdigit():
        return text
    return f"{sign}{int(whole):,}{point}{fraction}"


def money(amount) -> str:
    return f"{grouped(amount.number)} {amount.currency}" if amount is not None else ""


def held(values: dict) -> str:
    """Per-currency amounts on one line: `1,200.00 GBP · 30 USD`."""
    return " · ".join(f"{grouped(number)} {currency}" for currency, number in values.items()) or "—"


def line_chart(points: list, keys: tuple[str, ...]) -> dict:
    """SVG paths for the position chart, scaled to the reference values that exist. `None` when none do."""
    series = {key: [None if getattr(p, key).reference_value is None else float(getattr(p, key).reference_value.number) for p in points] for key in keys}
    known = [v for values in series.values() for v in values if v is not None]
    if not known:
        return {}
    low, high = min(known + [0.0]), max(known + [0.0])
    span = (high - low) or 1.0
    top, bottom, step = 12.0, 128.0, 288 / max(len(points) - 1, 1)
    y = lambda v: round(bottom - (v - low) / span * (bottom - top), 1)  # noqa: E731
    lines = {}
    for key, values in series.items():
        parts, dots = [], []
        for index, v in enumerate(values):
            if v is None:
                continue
            x = round(16 + index * step, 1)
            parts.append(f"{'M' if not parts or values[index - 1] is None else 'L'} {x} {y(v)}")
            dots.append({"x": x, "y": y(v), "title": f"{points[index].date}: {grouped(f'{v:.2f}')}"})
        lines[key] = {"path": " ".join(parts), "dots": dots}
    return {"lines": lines, "zero": y(0.0), "from": str(points[0].date), "to": str(points[-1].date)}


def _flatten(value, prefix: str = "") -> list[str]:
    """A setting as short lines a person can read: `amount: 300 USD`, `accounts: Assets:Savings`."""
    if isinstance(value, dict):
        if set(value) == {"number", "currency"}:
            return [f"{prefix}{grouped(value['number'])} {value['currency']}"]
        found = []
        for key, inner in value.items():
            lines = _flatten(inner, "")
            found.append(f"{prefix}{key}: {lines[0]}" if len(lines) == 1 else f"{prefix}{key}:")
            if len(lines) > 1:
                found.extend(f"  {line}" for line in lines)
        return found
    if isinstance(value, list):
        return [", ".join(str(item) if not isinstance(item, dict) else "; ".join(_flatten(item)) for item in value)] if value else ["(none)"]
    return [f"{prefix}{value}"]


def _profile_block(operation) -> Block:
    from beancount_mcp.models.declarative import RecipeDefinition
    from beancount_mcp.recipes import declarative

    verb = "Remove" if operation.value is None else "Set"
    title = f"{verb} {operation.item} {operation.id}"
    if operation.value is None:
        return Block(title, lines=["This only changes how the ledger is treated, not its entries."])
    if operation.item == "tax_mark":
        from beancount_mcp.models.tax import KIND_HELP

        kind = operation.value.get("kind", "")
        return Block(f"{verb} the tax mark of {operation.id}", lines=[f"counts as: {kind} ({KIND_HELP.get(kind, '')})", *([f"note: {operation.value['note']}"] if operation.value.get("note") else [])])
    if operation.item == "preference":
        return Block(f"{verb} the standing rule {operation.id}", lines=[f"\u201c{operation.value.get('text', '')}\u201d", "Agents will follow this from now on, unless you say otherwise."])
    if operation.item == "aliases":
        return Block(f"{verb} other names for {operation.id}", lines=[", ".join(operation.value.get("names", [])), "Agents will take any of these names to mean this account."])
    if operation.item == "recipe":
        try:
            lines = declarative.summary(RecipeDefinition.model_validate(operation.value))
        except ValueError:
            lines = _flatten(operation.value)
        return Block(f"{title}: {operation.value.get('title', '')}", lines=lines)
    return Block(title, lines=_flatten(operation.value))


def describe(operation: Operation) -> list[Block]:
    match operation.kind:
        case "add_transaction" | "update_transaction":
            t = operation.transaction
            head = " · ".join(str(part) for part in (t.date, t.payee, t.narration) if part)
            verb = "Add" if operation.kind == "add_transaction" else f"Change {operation.id}"
            postings = []
            for p in t.postings:
                text = money(p.units) + (f" @ {money(p.price)}" if p.price else "")
                postings.append((p.account, text))
            return [Block(f"{verb}: {head}", postings, [f"#{tag}" for tag in t.tags] + [f"^{link}" for link in t.links])]
        case "batch":
            return [block for member in operation.operations for block in describe(member)]
        case "add_directive" if operation.directive.kind == "document":
            name = operation.directive.path.rsplit("/", 1)[-1]
            return [Block(f"Attach receipt {name} to {operation.directive.account}", receipt=operation.directive.path)]
        case "attach_receipt":
            return [Block(f"Attach receipt {operation.path.rsplit('/', 1)[-1]} to {operation.id}", receipt=operation.path)]
        case "set_profile_item":
            return [_profile_block(operation)]
        case "clear_entries":
            lines = [f"each gets a cleared note dated {operation.cleared_on}"]
            if operation.closing_balance is not None:
                lines.append(f"asserts {grouped(operation.closing_balance.number)} {operation.closing_balance.currency} on {operation.cleared_on + dt.timedelta(days=1)}")
            return [Block(f"Mark {len(operation.ids)} entr{'y' if len(operation.ids) == 1 else 'ies'} of {operation.account} cleared by a statement", lines=lines)]
        case "set_option":
            return [Block(f"{'Clear' if operation.remove else 'Set'} the ledger option {operation.name}" + ("" if operation.remove and operation.name != "operating_currency" else f": {operation.value}"))]
        case "open_account":
            lines = [f"currencies: {', '.join(operation.currencies)}"] if operation.currencies else []
            if operation.type:
                lines.append(f"type: {operation.type}")
            if operation.details:
                lines.append("bank details: " + ", ".join(operation.details.model_dump(exclude_none=True)))
            return [Block(f"Open {operation.account} from {operation.date}", lines=lines)]
        case "close_account":
            return [Block(f"Close {operation.account} on {operation.date}")]
        case "reconcile":
            line = f"Balance of {operation.account} is {money(operation.amount)} on {operation.date}"
            return [Block(line, lines=[f"difference booked against {operation.pad_account}"] if operation.pad_account else [])]
        case "set_account_details":
            changes = [f"set {name}" for name in operation.set.model_dump(exclude_none=True)]
            changes += [f"clear {name}" for name in operation.clear]
            return [Block(f"Bank details of {operation.account}", lines=changes)]
        case "delete_transaction" | "delete_directive":
            return [Block(f"Delete {operation.id}")]
        case _:
            return [Block(operation.kind.replace("_", " "))]
