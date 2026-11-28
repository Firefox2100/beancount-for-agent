from pathlib import Path

import pytest
from beancount import loader
from beancount.core import data

from beancount_mcp.models import Layout

AGENT = {"X-Actor": "agent", "X-Client-Id": "mcp"}
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 40 + b"sainsburys"
MAIN = "main.beancount"


def expense(client, ledger="wide", **body):
    return client.post("/agent/expenses", headers=AGENT, json={"ledger": ledger, **body})


def approve(client, ledger, change):
    return client.post(f"/ledgers/{ledger}/changes/{change['id']}/approve", json={})


def postings(change):
    operation = change["operation"]
    transaction = (operation["operations"][0] if operation["kind"] == "batch" else operation)["transaction"]
    return [(p["account"], p["units"]["number"]) for p in transaction["postings"]]


# ------------------------------------------------------------------------------------------------ splits

def test_one_payment_is_spread_over_several_accounts_and_the_parts_may_be_formulas(client, wide_ledger):
    made = expense(client, from_account="Checking", date="2026-11-28", payee="Sainsbury's", splits=[
        {"account": "Food", "amount": "4.00 + 1.30 + 1.85 + 1.65 + 1.65 USD"}, {"account": "Expenses:Fees", "amount": "1.85 + 3.50 USD"}])
    assert made.status_code == 201, made.text
    assert postings(made.json()) == [("Expenses:Food", "10.45"), ("Expenses:Fees", "5.35"), ("Assets:Bank:Checking", "-15.80")]
    assert approve(client, "wide", made.json()).status_code == 200
    (transaction,) = client.get("/ledgers/wide/transactions").json()["items"]
    assert [(p["account"], p["units"]["number"]) for p in transaction["postings"]] == postings(made.json())
    assert client.get("/ledgers/wide").json()["errors"] == []


def test_the_total_is_checked_when_it_is_given_and_a_bad_split_says_what_to_fix(client, wide_ledger):
    parts = [{"account": "Food", "amount": "10 USD"}, {"account": "Fees", "amount": "5 USD"}]
    assert expense(client, from_account="Checking", amount="15 USD", splits=parts).status_code == 201
    wrong = expense(client, from_account="Checking", amount="16 USD", splits=parts)
    assert wrong.status_code == 422 and "add up to 15 USD but the amount is 16 USD" in wrong.json()["detail"] and "check against the receipt" in wrong.json()["detail"]
    one = expense(client, from_account="Checking", splits=parts[:1])
    assert one.status_code == 422 and "at least two parts" in one.json()["detail"]
    mixed = expense(client, from_account="Checking", splits=[{"account": "Food", "amount": "10 USD"}, {"account": "Fees", "amount": "5 EUR"}])
    assert mixed.status_code == 422 and "one currency" in mixed.json()["detail"]
    neither = expense(client, from_account="Checking")
    assert neither.status_code == 422 and "or splits" in neither.json()["detail"]
    unknown = expense(client, from_account="Checking", splits=[{"account": "Food", "amount": "1 USD"}, {"account": "Zzzz", "amount": "1 USD"}])
    assert unknown.status_code == 422 and unknown.json()["code"] == "unknown_account"
    assert client.get("/ledgers/wide/changes").json()[0]["status"] == "pending" and len(client.get("/ledgers/wide/changes").json()) == 1


def test_a_split_on_a_credit_card_keeps_the_cards_own_accounting(client, card_ledger):
    client.post("/ledgers/cards/accounts", json={"account": "Expenses:Gifts", "date": "2026-01-01"})
    made = expense(client, "cards", from_account="Liabilities:Card:Main", date="2026-03-02", splits=[
        {"account": "Food", "amount": "30 USD"}, {"account": "Gifts", "amount": "12.50 USD"}])
    assert made.status_code == 201, made.text
    assert postings(made.json()) == [("Expenses:Food", "30"), ("Expenses:Gifts", "12.50"), ("Liabilities:Card:Main", "-42.50")]
    assert approve(client, "cards", made.json()).status_code == 200 and client.get("/ledgers/cards").json()["errors"] == []


def test_an_account_with_no_recipe_takes_a_split_too_and_a_receipt_rides_along(client, wide_ledger):
    path = client.post("/ledgers/wide/receipts", files={"file": ("r.jpg", JPEG)}).json()["path"]
    made = expense(client, from_account="Assets:Invest:Cash", receipt=path.rsplit("/", 1)[-1], splits=[
        {"account": "Food", "amount": "3 USD"}, {"account": "Fees", "amount": "2 USD"}])
    assert made.status_code == 201, made.text
    operation = made.json()["operation"]
    assert operation["kind"] == "batch" and [(p["account"], p["units"]["number"]) for p in operation["operations"][0]["transaction"]["postings"]] == [
        ("Expenses:Food", "3"), ("Expenses:Fees", "2"), ("Assets:Invest:Cash", "-5")]
    assert approve(client, "wide", made.json()).status_code == 200 and client.get("/ledgers/wide").json()["errors"] == []


# ---------------------------------------------------------------------------------- one document, several transactions

def book(client, narration, account="Assets:Bank", day="2026-03-02"):
    body = {"date": day, "narration": narration, "postings": [
        {"account": "Expenses:Food", "units": {"number": "1", "currency": "USD"}}, {"account": account, "units": {"number": "-1", "currency": "USD"}}]}
    response = client.post("/ledgers/main/transactions", json=body)
    assert response.status_code == 201, response.text
    return response.json()["transaction"]["id"]


def documents(ledger_dir):
    entries, errors, _ = loader.load_file(str(ledger_dir / MAIN))
    return errors, [(e.account, Path(e.filename).name) for e in entries if isinstance(e, data.Document)]


@pytest.mark.parametrize("layout", [Layout.SINGLE, Layout.YEARLY])
def test_a_receipt_can_belong_to_several_transactions_with_one_document_entry_per_account(make_client, tmp_path, layout):
    client = make_client(layout)
    client.post("/ledgers", json={"id": "main", "operating_currencies": ["USD"]})
    for account in ("Assets:Bank", "Assets:Cash", "Expenses:Food"):
        client.post("/ledgers/main/accounts", json={"account": account, "date": "2026-01-01"})
    first, second, third = book(client, "one"), book(client, "two", day="2026-03-05"), book(client, "three", "Assets:Cash")
    receipt = client.post("/ledgers/main/receipts", files={"file": ("r.jpg", JPEG)}).json()
    for ident in (first, second, third, first):
        done = client.post("/ledgers/main/receipts/attach", params={"transaction": ident, "path": receipt["path"]})
        assert done.status_code == 200, done.text

    errors, linked = documents(tmp_path / "data" / "main")
    name = receipt["path"].rsplit("/", 1)[-1]
    assert errors == []
    assert sorted(linked) == sorted([("Assets:Bank", name), ("Assets:Cash", name)]), "one entry per account, not per transaction"
    for ident in (first, second, third):
        assert client.get(f"/ledgers/main/transactions/{ident}").json()["meta"] == {"document": name}
    listed = client.get("/ledgers/main/receipts").json()
    assert len(listed) == 1 and listed[0]["linked"] is True and sorted(listed[0]["transactions"]) == sorted([first, second, third])


def test_the_agent_is_told_a_receipt_is_already_attached_and_may_use_it_for_another_entry(tmp_path):
    import io

    from fastapi.testclient import TestClient
    from PIL import Image

    from beancount_mcp.api.app import create_app
    from beancount_mcp.config import Settings
    from beancount_mcp.ocr import OcrRegistry
    from beancount_mcp.ocr.base import OcrBackend, OcrBox

    class Fake(OcrBackend):
        id, title = "fake", "Fake"

        def recognise(self, image):
            return [OcrBox("TOTAL 5.30", 0, 0, 100, 20, 0.97)]

    registry = OcrRegistry()
    registry.register(Fake())
    client = TestClient(create_app(Settings(data_dir=tmp_path / "d", receipts_ocr_enabled=True, receipts_ocr_backend="fake", _env_file=None), ocr=registry))
    client.post("/ledgers", json={"id": "main", "operating_currencies": ["USD"]})
    for account in ("Assets:Bank", "Expenses:Food"):
        client.post("/ledgers/main/accounts", json={"account": account, "date": "2026-01-01"})
    buffer = io.BytesIO()
    Image.new("RGB", (80, 60), "white").save(buffer, "PNG")
    path = client.post("/ledgers/main/receipts", files={"file": ("r.png", buffer.getvalue())}).json()["path"]
    assert client.get("/agent/receipts/read", params={"receipt": path}, headers=AGENT).json()["linked_to"] == []

    first = client.post("/agent/expenses", headers=AGENT, json={"from_account": "Bank", "expense_account": "Food", "amount": "3 USD", "date": "2026-03-02", "receipt": path})
    assert client.post(f"/ledgers/main/changes/{first.json()['id']}/approve", json={}).status_code == 200
    seen = client.get("/agent/receipts/read", params={"receipt": path}, headers=AGENT).json()["linked_to"]
    assert len(seen) == 1

    second = client.post("/agent/expenses", headers=AGENT, json={"from_account": "Bank", "expense_account": "Food", "amount": "2 USD", "date": "2026-03-03", "receipt": path})
    assert second.status_code == 201 and client.post(f"/ledgers/main/changes/{second.json()['id']}/approve", json={}).status_code == 200
    assert len(client.get("/agent/receipts/read", params={"receipt": path}, headers=AGENT).json()["linked_to"]) == 2
    entries, errors, _ = loader.load_file(str(tmp_path / "d" / "main" / MAIN))
    assert errors == [] and len([e for e in entries if isinstance(e, data.Document)]) == 1
