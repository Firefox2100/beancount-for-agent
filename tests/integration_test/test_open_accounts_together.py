"""An entry and the accounts it needs, proposed and approved as one change."""

AGENT = {"X-Actor": "agent", "X-Client-Id": "mcp"}


def post(client, path, **body):
    return client.post(path, headers=AGENT, json={"ledger": "wide", **body})


def approve(client, change):
    return client.post(f"/ledgers/wide/changes/{change['id']}/approve", json={})


def kinds(change):
    return [member["kind"] for member in change["operation"]["operations"]]


def test_an_expense_can_open_the_account_it_needs_in_the_same_proposal(client, wide_ledger):
    made = post(client, "/agent/expenses", from_account="Checking", expense_account="Expenses:Gifts", amount="78 USD", date="2026-12-01",
                open_accounts=[{"account": "Expenses:Gifts"}])
    assert made.status_code == 201, made.text
    change = made.json()
    assert kinds(change) == ["open_account", "add_transaction"]
    assert change["operation"]["operations"][0]["date"] == "2026-12-01", "opened on the day of the entry"
    assert approve(client, change).status_code == 200
    assert any(a["name"] == "Expenses:Gifts" for a in client.get("/ledgers/wide/accounts").json())
    assert client.get("/ledgers/wide").json()["errors"] == []


def test_a_split_and_a_new_card_work_the_same_way(client, wide_ledger):
    made = post(client, "/agent/expenses", from_account="Liabilities:Card:Travel", date="2026-12-01",
                splits=[{"account": "Expenses:Gifts", "amount": "78 USD"}, {"account": "Fees", "amount": "2 USD"}],
                open_accounts=[{"account": "Expenses:Gifts"}, {"account": "Liabilities:Card:Travel", "type": "credit_card", "currencies": ["USD"]}])
    assert made.status_code == 201, made.text
    assert kinds(made.json()) == ["open_account", "open_account", "add_transaction"]
    assert approve(client, made.json()).status_code == 200
    assert client.get("/ledgers/wide").json()["errors"] == []


def test_income_transfers_and_recipes_take_new_accounts_too(client, wide_ledger):
    income = post(client, "/agent/income", to_account="Checking", income_account="Income:Bonus", amount="100 USD", date="2026-12-01",
                  open_accounts=[{"account": "Income:Bonus"}])
    assert income.status_code == 201, income.text and kinds(income.json()) == ["open_account", "add_transaction"]
    transfer = post(client, "/agent/transfers", from_account="Checking", to_account="Assets:Bank:Holiday", amount="50 USD", date="2026-12-01",
                    open_accounts=[{"account": "Assets:Bank:Holiday", "type": "savings", "currencies": ["USD"]}])
    assert transfer.status_code == 201, transfer.text
    recipe = post(client, "/agent/actions", account="Checking", recipe="spend", date="2026-12-01",
                  params={"expense_account": "Expenses:Books", "amount": "12 USD", "date": "2026-12-01"}, open_accounts=[{"account": "Expenses:Books"}])
    assert recipe.status_code == 201, recipe.text
    for change in (income.json(), transfer.json(), recipe.json()):
        assert approve(client, change).status_code == 200
    assert client.get("/ledgers/wide").json()["errors"] == []


def test_what_cannot_be_opened_together_is_refused_with_the_reason(client, wide_ledger):
    already = post(client, "/agent/expenses", from_account="Checking", expense_account="Food", amount="1 USD", open_accounts=[{"account": "Expenses:Food"}])
    assert already.status_code == 422 and "already open" in already.json()["detail"]
    late = post(client, "/agent/expenses", from_account="Checking", expense_account="Expenses:Gifts", amount="1 USD", date="2026-12-01",
                open_accounts=[{"account": "Expenses:Gifts", "date": "2026-12-05"}])
    assert late.status_code == 422 and "after the entry" in late.json()["detail"]
    twice = post(client, "/agent/expenses", from_account="Checking", expense_account="Expenses:Gifts", amount="1 USD",
                 open_accounts=[{"account": "Expenses:Gifts"}, {"account": "Expenses:Gifts"}])
    assert twice.status_code == 422 and "listed twice" in twice.json()["detail"]
    missing = post(client, "/agent/expenses", from_account="Checking", expense_account="Expenses:Gifts", amount="1 USD")
    assert missing.status_code == 422 and missing.json()["code"] == "unknown_account"
    assert client.get("/ledgers/wide/changes").json() == []
