import re



def csrf_of(page: str) -> str:
    return re.search(r'name="csrf" content="([0-9a-f]+)"', page).group(1)


def post(client, path, **fields):
    token = csrf_of(client.get("/ui/").text)
    return client.post(path, data={"csrf": token, **fields}, follow_redirects=False)


def test_rules_are_added_changed_and_removed_on_the_accounts_page(client, wide_ledger):
    assert post(client, "/ui/ledgers/wide/preferences", text="Pay with Checking unless I say otherwise").status_code == 303
    page = client.get("/ui/ledgers/wide/accounts").text
    assert "What agents should know" in page and "Pay with Checking unless I say otherwise" in page
    rule_id = next(iter(client.get("/agent/preferences", params={"ledger": "wide"}, headers={"X-Actor": "agent"}).json()["preferences"]))
    post(client, "/ui/ledgers/wide/preferences", id=rule_id, text="Pay with the Yuan account")
    assert client.get("/agent/preferences", params={"ledger": "wide"}, headers={"X-Actor": "agent"}).json()["preferences"] == {rule_id: "Pay with the Yuan account"}
    post(client, "/ui/ledgers/wide/preferences", id=rule_id, text="x", remove="1")
    assert client.get("/agent/preferences", params={"ledger": "wide"}, headers={"X-Actor": "agent"}).json()["preferences"] == {}


def test_an_account_gets_other_names_and_a_clash_is_explained(client, wide_ledger):
    done = post(client, "/ui/ledgers/wide/accounts/Assets:Bank:Yuan/aliases", names="BoC，中国银行, 白金卡")
    assert done.status_code == 303 and "kind=error" not in done.headers["location"]
    assert "BoC, 中国银行, 白金卡" in client.get("/ui/ledgers/wide/accounts/Assets:Bank:Yuan").text
    assert "BoC, 中国银行, 白金卡" in client.get("/ui/ledgers/wide/accounts").text
    clash = post(client, "/ui/ledgers/wide/accounts/Assets:Bank:Checking/aliases", names="boc")
    assert "kind=error" in clash.headers["location"] and "already" in clash.headers["location"]
    post(client, "/ui/ledgers/wide/accounts/Assets:Bank:Yuan/aliases", names="")
    assert client.get("/agent/preferences", params={"ledger": "wide"}, headers={"X-Actor": "agent"}).json()["aliases"] == {}


def test_a_proposed_rule_reads_plainly_in_the_inbox(client, wide_ledger):
    client.post("/agent/setup", headers={"X-Actor": "agent", "X-Client-Id": "mcp"}, json={"ledger": "wide", "item": "preference", "id": "salary", "value": {"text": "Salary goes into Checking"}})
    client.post("/agent/setup", headers={"X-Actor": "agent", "X-Client-Id": "mcp"}, json={"ledger": "wide", "item": "aliases", "id": "Assets:Bank:Yuan", "value": {"names": ["白金卡"]}})
    inbox = client.get("/ui/").text
    assert "Salary goes into Checking" in inbox and "Agents will follow this" in inbox
    assert "白金卡" in inbox and "other names for Assets:Bank:Yuan" in inbox
