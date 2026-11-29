AGENT = {"X-Actor": "agent", "X-Client-Id": "mcp"}


def owe(client, amount):
    made = client.post("/agent/expenses", headers=AGENT, json={"ledger": "cards", "from_account": "Liabilities:Card:Main", "expense_account": "Food", "amount": f"{amount} USD", "date": "2026-03-02"})
    assert made.status_code == 201, made.text
    assert client.post(f"/ledgers/cards/changes/{made.json()['id']}/approve", json={}).status_code == 200


def test_nothing_owed_is_said_plainly(client, card_ledger):
    refused = client.post("/ledgers/cards/analytics/debt-plan", json={})
    assert refused.status_code == 422 and "nothing to plan" in refused.json()["detail"]


def test_the_plan_is_served_to_users_and_agents_and_names_what_it_assumed(client, card_ledger):
    owe(client, 500)
    for path, body, headers in (("/ledgers/cards/analytics/debt-plan", {"monthly_budget": "100"}, {}), ("/agent/analytics/debt-plan", {"ledger": "cards", "monthly_budget": "100", "debts": [{"account": "Main", "rate": "20"}]}, AGENT)):
        got = client.post(path, headers=headers, json=body)
        assert got.status_code == 200, got.text
        plan = got.json()
        assert plan["total_owed"] == "500.00" and plan["debts"][0]["account"] == "Liabilities:Card:Main" and plan["debt_free"] is not None
        assert plan["assumptions"]
