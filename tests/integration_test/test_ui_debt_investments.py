AGENT = {"X-Actor": "agent", "X-Client-Id": "mcp"}


def test_the_debt_page_says_when_nothing_is_owed_and_is_in_the_nav(client, card_ledger):
    page = client.get("/ui/ledgers/cards/debt")
    assert page.status_code == 200 and "nothing to plan" in page.text
    for link in ("/ui/ledgers/cards/debt", "/ui/ledgers/cards/investments"):
        assert link in client.get("/ui/ledgers/cards/forecast").text


def test_the_debt_page_shows_a_plan_with_what_it_assumed(client, card_ledger):
    made = client.post("/agent/expenses", headers=AGENT, json={"ledger": "cards", "from_account": "Liabilities:Card:Main", "expense_account": "Food", "amount": "500 USD", "date": "2026-03-02"})
    assert client.post(f"/ledgers/cards/changes/{made.json()['id']}/approve", json={}).status_code == 200
    page = client.get("/ui/ledgers/cards/debt?budget=100&strategy=snowball")
    assert "Debt free by" in page.text and "Liabilities:Card:Main" in page.text and "assumed" in page.text
    assert "Debt free by" in client.get("/ui/ledgers/cards/debt?budget=100&strategy=minimum").text
    assert "budget" in client.get("/ui/ledgers/cards/debt?budget=abc").text


def test_the_investments_page_is_empty_without_trades(client, card_ledger):
    page = client.get("/ui/ledgers/cards/investments")
    assert page.status_code == 200 and "Nothing is held" in page.text
