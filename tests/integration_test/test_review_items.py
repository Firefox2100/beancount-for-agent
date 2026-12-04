"""Items taken from the design review: each is small, and each is pinned here."""

import pytest

AGENT = {"X-Actor": "agent", "X-Client-Id": "mcp"}
TARGET = {"number": "1000", "currency": "USD"}


def goal(*accounts, title="g"):
    return {"title": title, "accounts": list(accounts), "target": TARGET}


def test_two_goals_counting_the_same_money_are_told_so(client, wide_ledger):
    client.put("/ledgers/wide/goals/holiday", json=goal("Assets:Bank:Fixed", title="Holiday"))
    client.put("/ledgers/wide/goals/car", json=goal("Assets:Bank", title="Car"))
    client.put("/ledgers/wide/goals/alone", json=goal("Assets:Wallet", title="Alone"))
    by_id = {g["id"]: g for g in client.get("/agent/goals", params={"ledger": "wide"}, headers=AGENT).json()}
    assert by_id["holiday"]["overlaps"] == ["car"] and by_id["car"]["overlaps"] == ["holiday"] and by_id["alone"]["overlaps"] == []


def test_a_new_profile_records_its_format_and_an_old_one_is_read_and_brought_forward(client, wide_ledger, tmp_path):
    client.put("/ledgers/wide/goals/g", json=goal("Assets:Wallet"))
    profile_file = tmp_path / "data" / "wide" / ".sidecar" / "profile.toml"
    assert "schema_version = 2" in profile_file.read_text()
    for old in ("schema_version = 1\n", ""):  # version 1 written out, or no version at all, which means 1
        profile_file.write_text(profile_file.read_text().replace("schema_version = 2\n", old).replace("schema_version = 1\n", old))
        read = client.get("/ledgers/wide/profile").json()["profile"]
        assert read["schema_version"] == 2 and read["goals"]["g"] and read["preferences"] == {} and read["aliases"] == {}


def test_a_profile_from_a_newer_service_is_refused_not_guessed_at(client, wide_ledger, tmp_path):
    client.put("/ledgers/wide/goals/g", json=goal("Assets:Wallet"))
    profile_file = tmp_path / "data" / "wide" / ".sidecar" / "profile.toml"
    profile_file.write_text(profile_file.read_text().replace("schema_version = 2", "schema_version = 99"))
    refused = client.get("/ledgers/wide/profile")
    assert refused.status_code == 409 and "format version 99" in refused.json()["detail"] and "update the service" in refused.json()["detail"]
    profile_file.write_text(profile_file.read_text().replace("schema_version = 99", "schema_version = 0"))
    assert client.get("/ledgers/wide/profile").status_code == 409


def test_a_built_in_recipe_can_be_tried_without_leaving_a_proposal_behind(client, wide_ledger):
    shown = client.post("/agent/recipes/preview", headers=AGENT, json={
        "ledger": "wide", "id": "spend", "account": "Checking", "params": {"expense_account": "Expenses:Fees", "amount": "4 USD", "date": "2026-02-03"}})
    assert shown.status_code == 200, shown.text
    assert [(p["account"], p["units"]["number"]) for p in shown.json()["transaction"]["postings"]] == [("Expenses:Fees", "4"), ("Assets:Bank:Checking", "-4")]
    assert client.get("/ledgers/wide/changes").json() == [] and client.get("/ledgers/wide/transactions").json()["total"] == 0
    bad = client.post("/agent/recipes/preview", headers=AGENT, json={"ledger": "wide", "id": "spend", "account": "Checking", "params": {"expense_account": "Expenses:Nowhere", "amount": "4 USD"}})
    assert bad.status_code == 422
    unknown = client.post("/agent/recipes/preview", headers=AGENT, json={"ledger": "wide", "id": "nope", "account": "Checking", "params": {}})
    assert unknown.status_code == 404


# ---------------------------------------------------------------- compact proposals, provenance, lookups, pagination

def statement(client, count):
    lines = [{"date": f"2026-03-{day:02d}", "amount": "-1.00", "description": f"Item {day}"} for day in range(1, count + 1)]
    body = {"ledger": "main", "account": "Bank", "currency": "USD", "lines": lines, "label": "Big"}
    return client.post("/agent/statements", json=body, headers=AGENT).json()["id"]


def test_a_large_proposal_comes_back_as_a_summary_and_the_detail_is_fetched_on_request(client, ledger):
    import_id = statement(client, 8)
    made = client.post(f"/agent/imports/{import_id}/proposal", json={"ledger": "main", "default_account": "Food"}, headers=AGENT)
    assert made.status_code == 201, made.text
    body = made.json()
    assert body["operation"] is None and body["summary"]["operations"] == 8
    assert len(body["summary"]["lines"]) == 5 and body["summary"]["more_lines"] == 3
    assert body["summary"]["moved"] == {"USD": "8"} or body["summary"]["moved"] == {"USD": "8.00"}
    assert body["summary"]["accounts"] == ["Assets:Bank", "Expenses:Food"] or set(body["summary"]["accounts"]) == {"Assets:Bank", "Expenses:Food"}
    assert (body["summary"]["first_date"], body["summary"]["last_date"]) == ("2026-03-01", "2026-03-08")
    assert body["provenance"]["kind"] == "import" and body["provenance"]["ref"] == import_id and "lines 1, 2, 3" in body["provenance"]["detail"]

    again = client.get(f"/agent/proposals/{body['id']}", params={"ledger": "main"}, headers=AGENT).json()
    assert again["operation"] is None and again["summary"]["operations"] == 8
    whole = client.get(f"/agent/proposals/{body['id']}", params={"ledger": "main", "full": "true"}, headers=AGENT).json()
    assert whole["operation"]["kind"] == "batch" and len(whole["operation"]["operations"]) == 8
    listed = client.get("/agent/proposals", params={"ledger": "main"}, headers=AGENT).json()
    assert listed[0]["operation"] is None and listed[0]["summary"]["operations"] == 8


def test_a_small_proposal_keeps_its_operation_and_says_where_it_came_from(client, wide_ledger):
    made = client.post("/agent/actions", headers=AGENT, json={"ledger": "wide", "account": "Checking", "recipe": "spend", "params": {"expense_account": "Expenses:Fees", "amount": "4 USD"}})
    body = made.json()
    assert body["operation"]["kind"] == "add_transaction" and body["summary"]["operations"] == 1
    assert body["provenance"] == {"kind": "recipe", "ref": "spend", "detail": None, "receipts": []}


def test_the_inbox_says_where_a_proposal_came_from(client, ledger):
    import_id = statement(client, 2)
    client.post(f"/agent/imports/{import_id}/proposal", json={"ledger": "main", "default_account": "Food"}, headers=AGENT)
    page = client.get("/ui/").text
    assert "Source: import" in page and "lines 1, 2" in page


def test_a_transaction_is_found_by_its_id_and_a_search_is_read_a_page_at_a_time(client, ledger):
    ids = []
    for day in range(1, 6):
        made = client.post("/ledgers/main/transactions", json={"date": f"2026-03-0{day}", "narration": f"n{day}", "postings": [
            {"account": "Expenses:Food", "units": {"number": "1", "currency": "USD"}}, {"account": "Assets:Bank"}]})
        ids.append(made.json()["transaction"]["id"])
    first = client.get("/agent/transactions", params={"ledger": "main", "limit": 2}, headers=AGENT).json()
    assert (first["total"], first["offset"], first["next_offset"], len(first["items"])) == (5, 0, 2, 2)
    second = client.get("/agent/transactions", params={"ledger": "main", "limit": 2, "offset": 2}, headers=AGENT).json()
    last = client.get("/agent/transactions", params={"ledger": "main", "limit": 2, "offset": 4}, headers=AGENT).json()
    assert second["next_offset"] == 4 and last["next_offset"] is None and len(last["items"]) == 1
    seen = [t["id"] for page in (first, second, last) for t in page["items"]]
    assert sorted(seen) == sorted(ids) and len(set(seen)) == 5
    one = client.get(f"/agent/transactions/{ids[2]}", params={"ledger": "main"}, headers=AGENT)
    assert one.status_code == 200 and one.json()["narration"] == "n3"
    assert client.get("/agent/transactions/doesnotexist", params={"ledger": "main"}, headers=AGENT).status_code == 404


# ---------------------------------------------------------------- errors a program can act on

def test_an_ambiguous_or_unknown_account_names_the_candidates_in_a_field(client, wide_ledger):
    ambiguous = client.post("/agent/expenses", headers=AGENT, json={"ledger": "wide", "from_account": "Yuan", "expense_account": "Expenses:Fees", "amount": "1 CNY"})
    assert ambiguous.status_code == 422 or ambiguous.status_code == 201
    vague = client.post("/agent/expenses", headers=AGENT, json={"ledger": "wide", "from_account": "Bank", "expense_account": "Fees", "amount": "1 USD"})
    assert vague.status_code == 422 and vague.json()["code"] == "ambiguous_account"
    assert "Assets:Bank:Checking" in vague.json()["candidates"] and vague.json()["query"] == "Bank"
    unknown = client.post("/agent/expenses", headers=AGENT, json={"ledger": "wide", "from_account": "Checking", "expense_account": "Zzzz", "amount": "1 USD"})
    assert unknown.status_code == 422 and unknown.json()["code"] == "unknown_account" and unknown.json()["query"] == "Zzzz"


def test_the_other_failures_have_codes_too(client, wide_ledger, ledger_dir=None):
    stale = client.post("/ledgers/wide/transactions", json={"date": "2026-03-01", "narration": "x", "postings": [{"account": "Assets:Wallet", "units": {"number": "1", "currency": "USD"}}, {"account": "Income:Salary"}]}, headers={"If-Match": "0" * 64})
    assert stale.status_code == 412 and stale.json()["code"] == "stale_version"
    denied = client.put("/ledgers/wide/goals/g", json={"title": "x", "accounts": ["Assets:Wallet"], "target": TARGET}, headers=AGENT)
    assert denied.status_code == 403 and denied.json()["code"] == "user_only"
    missing_setting = client.post("/agent/actions", headers=AGENT, json={"ledger": "wide", "account": "Fixed", "recipe": "interest", "params": {"amount": "2 USD"}})
    assert missing_setting.status_code == 422 and missing_setting.json()["code"] == "missing_profile_setting" and missing_setting.json()["setting"] == "interest_account"
    wrong_recipe = client.post("/agent/actions", headers=AGENT, json={"ledger": "wide", "account": "Wallet", "recipe": "nope", "params": {}})
    assert wrong_recipe.status_code == 404 and wrong_recipe.json()["code"] == "unsupported_recipe"
    ambiguous_currency = client.post("/agent/actions", headers=AGENT, json={"ledger": "wide", "account": "Wallet", "recipe": "spend", "params": {"expense_account": "Expenses:Fees", "amount": "5"}})
    assert ambiguous_currency.status_code == 422 and ambiguous_currency.json()["code"] == "unresolved_currency"


def test_an_import_missing_accounts_says_which_lines(client, ledger):
    import_id = statement(client, 3)
    refused = client.post(f"/agent/imports/{import_id}/proposal", json={"ledger": "main", "categories": {"1": "Food"}}, headers=AGENT)
    assert refused.status_code == 422 and refused.json()["code"] == "import_category_incomplete" and refused.json()["lines"] == [2, 3]


def test_an_mcp_tool_error_leads_with_the_code_and_lists_the_fix(tmp_path):
    import asyncio

    from fastmcp import Client
    from fastmcp.exceptions import ToolError
    from fastapi.testclient import TestClient

    from beancount_mcp.api.app import create_app
    from beancount_mcp.config import Settings

    app = create_app(Settings(data_dir=tmp_path / "d", mcp_enabled=True, _env_file=None))
    web = TestClient(app)
    web.post("/ledgers", json={"id": "main"})
    for account in ("Assets:Bank:A", "Assets:Bank:B", "Expenses:Food"):
        web.post("/ledgers/main/accounts", json={"account": account, "date": "2026-01-01"})

    async def attempt():
        async with Client(app.state.mcp) as mcp:
            try:
                await mcp.call_tool("record_expense", {"from_account": "Bank", "expense_account": "Food", "amount": "1 USD"})
            except ToolError as error:
                return str(error)

    message = asyncio.run(attempt())
    assert message.startswith("[ambiguous_account]") and "candidates: Assets:Bank:A, Assets:Bank:B" in message


# ---------------------------------------------------------------- the tool surface a deployment registers

def test_a_deployment_can_register_only_the_tool_groups_it_wants(tmp_path):
    import asyncio

    import pytest
    from fastmcp import Client

    from beancount_mcp.api.app import create_app
    from beancount_mcp.config import Settings
    from beancount_mcp.mcp_server.server import TOOL_GROUPS

    async def names(groups):
        app = create_app(Settings(data_dir=tmp_path / groups.replace(",", "_"), mcp_enabled=True, mcp_tool_groups=groups, receipts_ocr_enabled=True, mcp_raw_transactions=True, _env_file=None))
        async with Client(app.state.mcp) as mcp:
            return {tool.name for tool in await mcp.list_tools()}

    everything = asyncio.run(names("all"))
    assert everything == set().union(*TOOL_GROUPS.values()), "every tool belongs to a group, and every group names real tools"
    assert sum(len(group) for group in TOOL_GROUPS.values()) == len(everything), "no tool is in two groups"
    lean = asyncio.run(names("core"))
    assert lean == TOOL_GROUPS["core"] and "get_budgets" not in lean and "record_expense" in lean
    assert asyncio.run(names("core, statements")) == TOOL_GROUPS["core"] | TOOL_GROUPS["statements"]
    with pytest.raises(ValueError, match="unknown tool group"):
        asyncio.run(names("core,nonsense"))
