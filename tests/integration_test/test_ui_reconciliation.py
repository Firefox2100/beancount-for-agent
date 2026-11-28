import re

import pytest

AGENT = {"X-Actor": "agent", "X-Client-Id": "mcp"}
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 40 + b"statement"


def csrf_of(page: str) -> str:
    return re.search(r'name="csrf" content="([0-9a-f]+)"', page).group(1)


@pytest.fixture
def statement(client, ledger):
    client.post("/ledgers/main/accounts", json={"account": "Equity:Opening", "date": "2026-01-01"})
    for day, amount, other, payee in (("2026-02-20", "1000", "Equity:Opening", None), ("2026-03-02", "-12.50", "Expenses:Food", "Cafe"), ("2026-03-08", "-20", "Expenses:Food", "Taxi")):
        client.post("/ledgers/main/transactions", json={"date": day, "payee": payee, "narration": "x", "postings": [
            {"account": "Assets:Bank", "units": {"number": amount, "currency": "USD"}}, {"account": other}]})
    path = client.post("/ledgers/main/receipts", files={"file": ("march.jpg", JPEG)}).json()["path"]
    body = {"ledger": "main", "account": "Bank", "currency": "USD", "label": "March", "start": "2026-03-01", "end": "2026-03-10",
            "opening_balance": "1000.00", "closing_balance": "987.50", "document": path,
            "lines": [{"date": "2026-03-02", "amount": "-12.50", "description": "Cafe"}]}
    return client.post("/agent/statements", json=body, headers=AGENT).json()["id"], path


def test_the_page_shows_the_document_the_figures_and_what_does_not_match_and_clears_on_request(client, statement):
    import_id, document = statement
    page = client.get(f"/ui/ledgers/main/imports/{import_id}").text
    assert "Read from this document" in page and 'alt="The statement document"' in page and document in page.replace("%2F", "/")
    assert "Reconciliation" in page and "Statement closes" in page and "987.50" in page and "In the ledger, not on the statement" in page
    assert "Taxi" in page and "Confirmed by the statement" in page and "by amount and date" in page
    assert "Mark 1 entry cleared" in page and "Also assert the closing balance" not in page

    sent = client.post(f"/ui/ledgers/main/imports/{import_id}/reconcile", data={"csrf": csrf_of(page)}, follow_redirects=False)
    assert sent.status_code == 303
    after = client.get(sent.headers["location"]).text
    assert "Marked cleared." in after and "cleared</span>" in after and "Mark 0" not in after
    assert client.get("/ledgers/main/transactions", params={"text": "Cafe"}).json()["items"][0]["meta"] == {"cleared": "2026-03-10"}


def test_a_proposal_to_clear_reads_clearly_in_the_inbox(client, statement):
    import_id, _ = statement
    proposal = client.post(f"/agent/imports/{import_id}/reconciliation/proposal", json={"ledger": "main"}, headers=AGENT)
    assert proposal.status_code == 201
    inbox = client.get("/ui/").text
    assert "Mark 1 entry of Assets:Bank cleared by a statement" in inbox and "each gets a cleared note dated 2026-03-10" in inbox


def test_clearing_needs_a_page_this_service_served(client, statement):
    import_id, _ = statement
    assert client.post(f"/ui/ledgers/main/imports/{import_id}/reconcile", data={"csrf": "wrong"}).status_code == 403
