import asyncio
from types import SimpleNamespace

from beancount_mcp.mcp_server.server import _request_approval


def test_a_client_that_advertises_elicitation_but_cannot_ask_leaves_the_proposal_pending():
    proposal = SimpleNamespace(
        id="c1", ledger_id="home", note=None, status="pending",
        operation=SimpleNamespace(model_dump_json=lambda **kwargs: "{}"),
    )

    class Agent:
        approved = False

        async def proposal(self, ledger, change_id, full):
            return proposal

        async def check_approval_request(self, ledger, change_id, caller, bind_session=True):
            return None

        async def approve_after_elicitation(self, ledger, change_id, caller, bind_session=True):
            self.approved = True
            return proposal

    class Context:
        session_id = "s"
        session = SimpleNamespace(client_capabilities=SimpleNamespace(elicitation=object()))

        async def elicit(self, message, response_type, **kwargs):
            raise RuntimeError("elicitation via server-initiated requests is unavailable on 2026-07-28 connections")

    agent = Agent()
    result = asyncio.run(_request_approval(agent, "c1", None, Context()))
    assert result.status == "pending" and agent.approved is False
