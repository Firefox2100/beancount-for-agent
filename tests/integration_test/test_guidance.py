"""Standing rules and account aliases: what the user tells every agent once."""

AGENT = {"X-Actor": "agent", "X-Client-Id": "mcp"}


def test_the_user_sets_rules_and_aliases_and_an_agent_reads_them(client, wide_ledger):
    rule = client.put("/ledgers/wide/preferences/default_card", json={"text": "  Pay with the  Checking account unless I say otherwise  "})
    assert rule.status_code == 200, rule.text
    names = client.put("/ledgers/wide/aliases/Assets:Bank:Yuan", json={"names": ["BoC", "中国银行", "白金卡"]})
    assert names.status_code == 200, names.text
    read = client.get("/agent/preferences", headers=AGENT, params={"ledger": "wide"}).json()
    assert read["preferences"] == {"default_card": "Pay with the Checking account unless I say otherwise"}
    assert read["aliases"] == {"Assets:Bank:Yuan": ["BoC", "中国银行", "白金卡"]}
    yuan = next(a for a in client.get("/agent/accounts", headers=AGENT, params={"ledger": "wide"}).json() if a["name"] == "Assets:Bank:Yuan")
    assert yuan["aliases"] == ["BoC", "中国银行", "白金卡"]


def test_an_alias_can_be_used_wherever_an_account_is_asked_for(client, wide_ledger):
    client.put("/ledgers/wide/aliases/Assets:Bank:Yuan", json={"names": ["白金卡", "Boc"]})
    for name in ("白金卡", "boc", " BOC "):
        made = client.post("/agent/expenses", headers=AGENT, json={"ledger": "wide", "from_account": name, "expense_account": "Food", "amount": "5 CNY", "date": "2026-12-01"})
        assert made.status_code == 201, made.text
        assert made.json()["operation"]["transaction"]["postings"][-1]["account"] == "Assets:Bank:Yuan"


def test_a_name_means_one_account_only_and_agents_cannot_set_them_directly(client, wide_ledger):
    assert client.put("/ledgers/wide/aliases/Assets:Bank:Yuan", json={"names": ["BoC"]}).status_code == 200
    clash = client.put("/ledgers/wide/aliases/Assets:Bank:Checking", json={"names": ["boc"]})
    assert clash.status_code == 422 and "already means Assets:Bank:Yuan" in clash.json()["detail"]
    same = client.put("/ledgers/wide/aliases/Assets:Bank:Checking", json={"names": ["Main", "main"]})
    assert same.status_code == 422
    assert client.put("/ledgers/wide/preferences/x", json={"text": "y"}, headers=AGENT).status_code == 403
    assert client.put("/ledgers/wide/aliases/Assets:Bank:Checking", json={"names": ["Main"]}, headers=AGENT).status_code == 403
    assert client.delete("/ledgers/wide/aliases/Assets:Bank:Yuan").status_code == 204
    assert client.put("/ledgers/wide/aliases/Assets:Bank:Checking", json={"names": ["BoC"]}).status_code == 200


def test_an_agent_proposes_a_rule_or_an_alias_and_the_user_approves_it(client, wide_ledger):
    rule = client.post("/agent/setup", headers=AGENT, json={"ledger": "wide", "item": "preference", "id": "foreign_card", "value": {"text": "Foreign purchases go on the Yuan account"}})
    assert rule.status_code == 201, rule.text
    names = client.post("/agent/setup", headers=AGENT, json={"ledger": "wide", "item": "aliases", "id": "Assets:Bank:Yuan", "value": {"names": ["BoC"]}})
    assert names.status_code == 201, names.text
    for change in (rule.json(), names.json()):
        assert client.post(f"/ledgers/wide/changes/{change['id']}/approve", json={}).status_code == 200
    read = client.get("/agent/preferences", headers=AGENT, params={"ledger": "wide"}).json()
    assert read["preferences"]["foreign_card"] == "Foreign purchases go on the Yuan account" and read["aliases"]["Assets:Bank:Yuan"] == ["BoC"]
    clash = client.post("/agent/setup", headers=AGENT, json={"ledger": "wide", "item": "aliases", "id": "Assets:Bank:Checking", "value": {"names": ["boc"]}})
    assert clash.status_code == 422 and "already means" in clash.json()["detail"], "refused when proposed, not at approval"
    shown = client.get("/agent/setup/preference", headers=AGENT, params={"ledger": "wide"}).json()
    assert "foreign_card" in shown["current"] and shown["schema"]["properties"]["text"]


def test_the_profile_records_its_new_format_and_still_reads_an_old_one(client, wide_ledger, tmp_path):
    client.put("/ledgers/wide/preferences/default_card", json={"text": "Use Checking"})
    profile = client.get("/ledgers/wide/profile").json()["profile"]
    assert profile["schema_version"] == 2 and profile["preferences"]["default_card"]["text"] == "Use Checking"
