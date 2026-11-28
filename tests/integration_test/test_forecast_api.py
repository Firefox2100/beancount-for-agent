import datetime as dt

AGENT = {"X-Actor": "agent", "X-Client-Id": "mcp"}
TODAY = dt.date.today()


def book(client, day, number, spend="Expenses:Food", asset="Assets:Bank:Checking"):
    body = {"date": day.isoformat(), "narration": "x", "postings": [
        {"account": spend, "units": {"number": number, "currency": "USD"}}, {"account": asset, "units": {"number": f"-{number}", "currency": "USD"}}]}
    assert client.post("/ledgers/wide/transactions", json=body).status_code == 201


def test_forecast_over_rest_and_for_agents(client, wide_ledger):
    # nothing recorded and no budgets: the service says what is missing instead of inventing a number
    empty = client.post("/ledgers/wide/analytics/forecast", json={})
    assert empty.status_code == 422 and "not enough history" in empty.json()["detail"]

    client.post("/ledgers/wide/transactions", json={"date": (TODAY - dt.timedelta(days=26)).isoformat(), "narration": "pay", "postings": [
        {"account": "Assets:Bank:Checking", "units": {"number": "5000", "currency": "USD"}}, {"account": "Income:Salary", "units": {"number": "-5000", "currency": "USD"}}]})
    for n in range(0, 20):
        book(client, TODAY - dt.timedelta(days=25) + dt.timedelta(days=n), "10")
    rest = client.post("/ledgers/wide/analytics/forecast", json={"horizon_days": 30, "paths": 200})
    assert rest.status_code == 200, rest.text
    body = rest.json()
    assert body["method"] == "run_rate" and body["confidence"] == "low" and body["currency"] == "USD"
    assert float(body["bands"][-1]["low"]) <= float(body["bands"][-1]["middle"]) <= float(body["bands"][-1]["high"])

    agent = client.post("/agent/analytics/forecast", headers=AGENT, json={"ledger": "wide", "horizon_days": 30, "paths": 200, "buffer": "100",
                        "one_offs": [{"date": (TODAY + dt.timedelta(days=3)).isoformat(), "amount": {"number": "99999", "currency": "USD"}, "label": "boat"}]})
    assert agent.status_code == 200, agent.text
    assert agent.json()["scenario"]["answer"] == "no" and "boat" in agent.json()["scenario"]["explanation"]
    assert client.post("/agent/analytics/forecast", headers=AGENT, json={"ledger": "wide", "accounts": ["Zzz"]}).status_code == 422
    assert client.post("/agent/analytics/forecast", headers=AGENT, json={"ledger": "wide", "horizon_days": 0}).status_code == 422


def test_patterns_over_rest_and_for_agents(client, wide_ledger):
    book(client, TODAY - dt.timedelta(days=3), "10")
    for kind in ("anomalies", "trends", "seasonality"):
        rest = client.get("/ledgers/wide/analytics/patterns", params={"kind": kind})
        assert rest.status_code == 200 and rest.json()["kind"] == kind and rest.json()["items"] == []
        agent = client.get("/agent/analytics/patterns", params={"ledger": "wide", "kind": kind, "account": "Food"}, headers=AGENT)
        assert agent.status_code == 200, agent.text
    assert client.get("/ledgers/wide/analytics/patterns", params={"kind": "magic"}).status_code == 422
    assert client.get("/ledgers/wide/analytics/patterns", params={"account": "Expenses:Nope"}).status_code == 422
