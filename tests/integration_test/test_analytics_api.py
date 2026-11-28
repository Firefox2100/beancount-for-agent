AGENT = {"X-Actor": "agent", "X-Client-Id": "mcp"}


def spend(client, day, amount, account="Expenses:Food"):
    body = {"date": day, "payee": "Shop", "narration": "x", "postings": [
        {"account": account, "units": {"number": amount, "currency": "USD"}}, {"account": "Assets:Bank:Checking", "units": {"number": f"-{amount}", "currency": "USD"}}]}
    made = client.post("/ledgers/wide/transactions", json=body)
    assert made.status_code == 201, made.text


def test_breakdown_over_rest_and_for_agents_and_calculate(client, wide_ledger):
    for day, amount in (("2026-02-02", "10"), ("2026-02-27", "20"), ("2027-02-03", "30")):
        spend(client, day, amount)
    body = {"measure": "spending", "group_by": "year", "samples": [{"label": "november", "months": [2], "end": "2027-12-31"}]}
    rest = client.post("/ledgers/wide/analytics/breakdown", json=body)
    assert rest.status_code == 200, rest.text
    assert {r["group"]: float(r["values"]["november"]["USD"]) for r in rest.json()["rows"]} == {"2026": 30, "2027": 30}
    # an agent names the account the way it would elsewhere and gets the same numbers
    agent = client.post("/agent/analytics/breakdown", headers=AGENT, json={"ledger": "wide", "group_by": "none", "account": "Food", "samples": [{"label": "a", "days": [1, 7], "end": "2027-12-31"}, {"label": "b", "days": [-7, -1], "end": "2027-12-31"}]})
    assert agent.status_code == 200, agent.text
    first, last = agent.json()["samples"]
    assert float(first["totals"]["USD"]) == 40 and float(last["totals"]["USD"]) == 20
    refused = client.post("/agent/analytics/breakdown", headers=AGENT, json={"ledger": "wide", "measure": "net", "group_by": "payee"})
    assert refused.status_code == 422 and "net can only be grouped by time" in refused.json()["detail"]
    assert client.post("/agent/analytics/breakdown", headers=AGENT, json={"ledger": "wide", "samples": [{"days": [3, -1]}]}).status_code == 422
    assert client.post("/ledgers/wide/analytics/breakdown", json={"account": "Expenses:Nope"}).status_code == 422
    assert client.get("/agent/calculate", params={"expression": "1250 * 12 / 365"}, headers=AGENT).json()["value"] == "41.10"
    assert client.get("/agent/calculate", params={"expression": "1 +"}, headers=AGENT).status_code == 422
