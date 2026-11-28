import re

AGENT = {"X-Actor": "agent", "X-Client-Id": "mcp"}


def book(client, day, number, income="Income:Salary", asset="Assets:Bank:Checking"):
    body = {"date": day, "narration": "x", "postings": [
        {"account": asset, "units": {"number": number, "currency": "USD"}}, {"account": income, "units": {"number": f"-{number}", "currency": "USD"}}]}
    made = client.post("/ledgers/wide/transactions", json=body)
    assert made.status_code == 201, made.text


def test_marks_regime_summary_and_the_agent_view(client, wide_ledger):
    book(client, "2026-06-01", "1000")
    book(client, "2026-06-02", "50", "Income:Interest")
    # nothing is marked: nothing is counted and the accounts are listed with a guess
    first = client.get("/agent/tax", params={"ledger": "wide"}, headers=AGENT).json()
    assert first["regime"] == "uk" and first["year"] == "2026-27" and first["income"] == []
    assert {u["account"]: u["suggestion"] for u in first["unmarked"]} == {"Income:Salary": "employment", "Income:Interest": "interest"}

    # a user marks accounts; an agent may not, and proposes instead
    assert client.put("/ledgers/wide/tax/marks/Income:Salary", json={"kind": "employment"}).status_code == 200
    assert client.put("/ledgers/wide/tax/marks/Income:Salary", json={"kind": "employment"}, headers=AGENT).status_code == 403
    assert client.put("/ledgers/wide/tax/marks/Income:Salary", json={"kind": "nonsense"}).status_code == 422
    proposal = client.post("/agent/setup", headers=AGENT, json={"ledger": "wide", "item": "tax_mark", "id": "Income:Interest", "value": {"kind": "interest", "note": "Bond"}})
    assert proposal.status_code == 201, proposal.text
    assert client.get("/ledgers/wide/tax/settings").json()["marks"].keys() == {"Income:Salary"}, "a proposal changes nothing until approved"
    assert client.post(f"/ledgers/wide/changes/{proposal.json()['id']}/approve", json={}).status_code == 200
    settings = client.get("/ledgers/wide/tax/settings").json()
    assert settings["marks"]["Income:Interest"] == {"kind": "interest", "note": "Bond"} and settings["regime"] == "uk"

    summary = client.get("/ledgers/wide/tax/summary", params={"year": "2026-27"}).json()
    assert summary["income"] == [] and summary["other_currencies"] == {"USD": "1050"}
    assert any("not converted" in n for n in summary["notes"])

    assert client.get("/ledgers/wide/tax/summary", params={"year": "2026-28"}).status_code == 422
    assert client.put("/ledgers/wide/tax/regime", json={"regime": "fr"}).status_code == 422
    assert client.put("/ledgers/wide/tax/regime", json={"regime": "uk"}).status_code == 200
    assert client.delete("/ledgers/wide/tax/marks/Income:Salary").status_code == 204
    assert "Income:Salary" not in client.get("/ledgers/wide/tax/settings").json()["marks"]
    old = client.get("/ledgers/wide/tax/summary", params={"year": "2031-32"}).json()
    assert old["estimate"] is None and any("no rates on file" in n for n in old["notes"])


def test_a_year_without_a_6_april_is_refused_rather_than_crashing(client, wide_ledger):
    # `0000-01` matches the shape YYYY-YY and its second year follows the first, but there is no year 0 to start in.
    for year in ("0000-01", "9999-00"):
        response = client.get("/ledgers/wide/tax/summary", params={"year": year})
        assert response.status_code == 422, response.text
        assert "is not a tax year" in response.json()["detail"]

def test_the_tax_page_marks_accounts_and_shows_the_summary(client, ledger):
    page = client.get("/ui/ledgers/main/tax")
    assert page.status_code == 200 and "not advice" in page.text and "UK personal income tax" in page.text
    token = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
    assert "Tax" in client.get("/ui/ledgers/main/overview").text
    bad = client.post("/ui/ledgers/main/tax/regime", data={"csrf": token, "regime": "fr"}, follow_redirects=True)
    assert "unknown tax regime" in bad.text
    ok = client.post("/ui/ledgers/main/tax/regime", data={"csrf": token, "regime": "uk"}, follow_redirects=True)
    assert "Changed the tax rules." in ok.text
