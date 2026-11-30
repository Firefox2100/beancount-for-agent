import asyncio
import datetime as dt

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client
from fastmcp.client.elicitation import ElicitResult

from beancount_mcp.api.app import create_app
from beancount_mcp.config import Settings
from beancount_mcp.ledger.errors import ApprovalRequired
from beancount_mcp.models import Caller, CreateLedgerRequest


def answering(value, asked):
    """The user's side of the question, as a client would show it: yes (True), no (False) or walk away (None)."""

    async def handler(message, response_type, params, context):
        asked.append(message)
        if value is None:
            return ElicitResult(action="cancel")
        return ElicitResult(action="accept", content={"approve": value})

    return handler


def test_the_user_is_asked_once_with_the_exact_operation_and_only_a_true_answer_commits(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "data", mcp_enabled=True, _env_file=None))
    answers = {"yes": [], "no": [], "walks away": []}

    async def main():
        async with Client(app.state.mcp) as setup:
            await setup.call_tool("create_ledger", {"id": "home", "operating_currencies": ["USD"]})
        outcomes = {}
        for label, value, account in (("no", False, "Assets:Cash"), ("walks away", None, "Assets:Wallet"), ("yes", True, "Assets:Bank")):
            async with Client(app.state.mcp, elicitation_handler=answering(value, answers[label])) as client:
                change = (await client.call_tool("open_account", {"account": account, "date": "2026-01-01"})).structured_content["id"]
                result = await client.call_tool("request_approval", {"change_id": change})
                outcomes[label] = (change, result.structured_content["status"])
        return outcomes

    outcomes = asyncio.run(main())
    assert {label: status for label, (_, status) in outcomes.items()} == {"no": "pending", "walks away": "pending", "yes": "approved"}
    assert all(len(asked) == 1 and "Exact proposed operation" in asked[0] for asked in answers.values())
    with TestClient(app) as http:
        for label, (change, status) in outcomes.items():
            assert http.get(f"/ledgers/home/changes/{change}").json()["status"] == status


def test_on_a_connection_with_a_lasting_session_only_that_session_may_ask(tmp_path):
    """The older protocol has sessions that last; there a proposal is approvable only through the one that made it."""
    app = create_app(Settings(data_dir=tmp_path / "data", mcp_enabled=True, _env_file=None))
    agent = app.state.agent_service

    async def main():
        await agent.create_ledger(CreateLedgerRequest(id="home", operating_currencies=["USD"]))
        change = await agent.open_account(None, "Assets:Bank", None, [], dt.date(2026, 1, 1), None, Caller(actor="agent", client_id="mcp", session_id="one"), None)
        await agent.check_approval_request(None, change.id, Caller(actor="agent", client_id="mcp", session_id="one"))
        with pytest.raises(ApprovalRequired):
            await agent.check_approval_request(None, change.id, Caller(actor="agent", client_id="mcp", session_id="two"))
        with pytest.raises(ApprovalRequired):
            await agent.check_approval_request(None, change.id, Caller(actor="agent", client_id="dsh", session_id="one"))
        await agent.check_approval_request(None, change.id, Caller(actor="agent", client_id="mcp", session_id="two"), bind_session=False)

    asyncio.run(main())
