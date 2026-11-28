import pytest

AGENT = {"X-Actor": "agent", "X-Client-Id": "mcp"}
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 40 + b"statement"


@pytest.fixture
def books(client, ledger):
    """A bank account that held 1,000 before March, with three entries typed in as they happened."""
    client.post("/ledgers/main/accounts", json={"account": "Equity:Opening", "date": "2026-01-01"})

    def book(day, amount, other="Expenses:Food", narration="x", payee=None):
        body = {"date": day, "payee": payee, "narration": narration, "postings": [
            {"account": "Assets:Bank", "units": {"number": amount, "currency": "USD"}}, {"account": other}]}
        response = client.post("/ledgers/main/transactions", json=body)
        assert response.status_code == 201, response.text
        return response.json()["transaction"]["id"]

    book("2026-02-20", "1000", "Equity:Opening", "Opening")
    return book, {"cafe": book("2026-03-02", "-12.50", payee="Cafe"), "shop": book("2026-03-05", "-40.00", payee="Shop"), "pending": book("2026-03-08", "-20.00", payee="Taxi")}


STATEMENT = {
    "ledger": "main", "account": "Bank", "currency": "USD", "label": "March", "start": "2026-03-01", "end": "2026-03-10",
    "opening_balance": "1000.00", "closing_balance": "940.50",
    "lines": [
        {"date": "2026-03-02", "amount": "-12.50", "description": "Cafe"},
        {"date": "2026-03-05", "amount": "-40.00", "description": "Shop"},
        {"date": "2026-03-09", "amount": "-7.00", "description": "Kiosk"},
    ],
}


def submit(client, **changes):
    return client.post("/agent/statements", json={**STATEMENT, **changes}, headers=AGENT)


def test_a_statement_is_held_up_against_the_ledger_and_the_difference_is_explained(client, books):
    review = submit(client)
    assert review.status_code == 201, review.text
    body = review.json()
    assert body["source"] == "agent" and body["format"] == "agent"
    assert any("read from a document by an agent" in w for w in body["warnings"])
    view = body["reconciliation"]
    assert [(m["line"], m["transaction"], m["how"], m["cleared"]) for m in view["matched"]] == [
        (1, books[1]["cafe"], "amount_and_date", False), (2, books[1]["shop"], "amount_and_date", False)]
    assert [(m["line"], m["amount"]) for m in view["missing_from_ledger"]] == [(3, "-7.00")]
    assert [(e["transaction"], e["amount"]) for e in view["not_on_statement"]] == [(books[1]["pending"], "-20.00")]
    assert (view["ledger_opening"], view["ledger_closing"], view["statement_closing"]) == ("1000.00", "927.50", "940.50")
    assert view["opening_difference"] == "0.00" and view["unexplained"] == "0.00"
    assert view["can_assert_balance"] is False and view["to_clear"] == 2
    assert any("not in the ledger" in note for note in view["notes"]) and any("not on the statement" in note for note in view["notes"])


def test_a_statement_whose_lines_do_not_add_up_is_refused_before_anything_is_kept(client, books):
    wrong = submit(client, closing_balance="900.00")
    assert wrong.status_code == 422 and "do not add up" in wrong.json()["detail"] and "read the document again" in wrong.json()["detail"]
    assert client.get("/ledgers/main/imports").json() == []
    assert submit(client, account="Expenses:Food").status_code == 422
    assert submit(client, lines=[]).status_code == 422
    assert submit(client, document="documents/receipts/2026/none.jpg").status_code == 422


def test_the_stored_document_the_lines_were_read_from_travels_with_the_statement(client, books):
    path = client.post("/ledgers/main/receipts", files={"file": ("march.jpg", JPEG)}).json()["path"]
    body = submit(client, document=path).json()
    assert body["document"] == path
    assert client.get(f"/ledgers/main/imports/{body['id']}").json()["document"] == path


def test_clearing_marks_only_the_confirmed_entries_and_is_proposed_not_applied(client, books):
    import_id = submit(client).json()["id"]
    proposal = client.post(f"/agent/imports/{import_id}/reconciliation/proposal", json={"ledger": "main"}, headers=AGENT)
    assert proposal.status_code == 201, proposal.text
    assert proposal.json()["operation"]["kind"] == "clear_entries" and sorted(proposal.json()["operation"]["ids"]) == sorted([books[1]["cafe"], books[1]["shop"]])
    assert client.get(f"/ledgers/main/transactions/{books[1]['cafe']}").json()["meta"] == {}

    assert client.post(f"/ledgers/main/changes/{proposal.json()['id']}/approve", json={}).status_code == 200
    for key in ("cafe", "shop"):
        assert client.get(f"/ledgers/main/transactions/{books[1][key]}").json()["meta"] == {"cleared": "2026-03-10"}
    assert client.get(f"/ledgers/main/transactions/{books[1]['pending']}").json()["meta"] == {}
    assert client.get("/ledgers/main").json()["errors"] == []
    after = client.get(f"/ledgers/main/imports/{import_id}").json()["reconciliation"]
    assert all(m["cleared"] for m in after["matched"]) and after["to_clear"] == 0
    again = client.post(f"/agent/imports/{import_id}/reconciliation/proposal", json={"ledger": "main"}, headers=AGENT)
    assert again.status_code == 422 and "nothing to clear" in again.json()["detail"]


def test_the_closing_balance_cannot_be_asserted_while_anything_differs_and_then_can(client, books):
    import_id = submit(client).json()["id"]
    refused = client.post(f"/agent/imports/{import_id}/reconciliation/proposal", json={"ledger": "main", "assert_balance": True}, headers=AGENT)
    assert refused.status_code == 422 and "cannot be asserted yet" in refused.json()["detail"]

    # the missing line is recorded, and the entry the bank never saw is removed
    lines = client.get(f"/agent/imports/{import_id}", params={"ledger": "main"}, headers=AGENT).json()["items"]
    new = next(line["number"] for line in lines if line["status"] == "new")
    made = client.post(f"/agent/imports/{import_id}/proposal", json={"ledger": "main", "categories": {str(new): "Expenses:Food"}}, headers=AGENT)
    assert client.post(f"/ledgers/main/changes/{made.json()['id']}/approve", json={}).status_code == 200
    assert client.delete(f"/ledgers/main/transactions/{books[1]['pending']}").status_code in (200, 204)

    view = client.get(f"/ledgers/main/imports/{import_id}/reconciliation").json()
    assert view["missing_from_ledger"] == [] and view["not_on_statement"] == [] or view["can_assert_balance"]
    assert view["ledger_closing"] == "940.50" and view["can_assert_balance"] is True
    assert client.post(f"/ledgers/main/imports/{import_id}/reconciliation/complete", params={"assert_balance": "true"}, headers=AGENT).status_code == 403
    done = client.post(f"/ledgers/main/imports/{import_id}/reconciliation/complete", params={"assert_balance": "true"})
    assert done.status_code == 200, done.text
    assertions = [r["directive"] for r in client.get("/ledgers/main/directives", params={"kind": "balance"}).json()["items"]]
    assert assertions == [{"kind": "balance", "date": "2026-03-11", "account": "Assets:Bank", "amount": {"number": "940.50", "currency": "USD"}, "tolerance": None}]
    assert client.get("/ledgers/main").json()["errors"] == []


def test_a_later_wrong_entry_now_breaks_the_asserted_balance_which_is_the_point(client, books):
    import_id = submit(client, lines=[STATEMENT["lines"][0], STATEMENT["lines"][1]], closing_balance="947.50", end="2026-03-07").json()["id"]
    client.delete(f"/ledgers/main/transactions/{books[1]['pending']}")
    client.post(f"/ledgers/main/imports/{import_id}/reconciliation/complete", params={"assert_balance": "true"})
    late = client.post("/ledgers/main/transactions", json={"date": "2026-03-06", "narration": "forgotten", "postings": [
        {"account": "Assets:Bank", "units": {"number": "-1", "currency": "USD"}}, {"account": "Expenses:Food"}]})
    assert late.status_code == 422


def test_an_entry_an_earlier_statement_cleared_is_neither_missing_nor_matched_again(client, books):
    first = submit(client).json()["id"]
    done = client.post(f"/ledgers/main/imports/{first}/reconciliation/complete")
    assert done.status_code == 200
    second = submit(client, label="again", lines=[STATEMENT["lines"][2]], opening_balance=None, closing_balance=None, start="2026-03-06", end="2026-03-31").json()
    view = second["reconciliation"]
    assert view["matched"] == [] and [m["line"] for m in view["missing_from_ledger"]] == [1]
    assert view["already_cleared"] == 0 and [e["transaction"] for e in view["not_on_statement"]] == [books[1]["pending"]]


def test_entries_in_one_file_are_all_marked_correctly_whatever_order_they_sit_in(client, books):
    book = books[0]
    extra = [book(f"2026-03-0{day}", "-1.00", narration=f"n{day}") for day in (3, 4, 6)]
    lines = [{"date": f"2026-03-0{d}", "amount": "-1.00", "description": f"n{d}"} for d in (3, 4, 6)]
    import_id = submit(client, lines=lines, opening_balance=None, closing_balance=None, start="2026-03-03", end="2026-03-06").json()["id"]
    assert client.post(f"/ledgers/main/imports/{import_id}/reconciliation/complete").status_code == 200
    for ident in extra:
        assert client.get(f"/ledgers/main/transactions/{ident}").json()["meta"] == {"cleared": "2026-03-06"}
    assert client.get("/ledgers/main").json()["errors"] == []
    narrations = sorted(t["narration"] for t in client.get("/ledgers/main/transactions").json()["items"] if t["narration"].startswith("n"))
    assert narrations == ["n3", "n4", "n6"]
