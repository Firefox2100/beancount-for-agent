import hmac
from typing import Annotated, Literal, cast

from fastapi import Depends, Header, HTTPException, Request, status as http_status

from beancount_mcp.models import Caller
from beancount_mcp.services.actions import ActionService
from beancount_mcp.services.agent import AgentService
from beancount_mcp.services.changes import ChangeService
from beancount_mcp.services.imports import ImportService
from beancount_mcp.services.ledgers import LedgerService
from beancount_mcp.services.receipts import ReceiptService
from beancount_mcp.services.reconciliation import ReconciliationService
from beancount_mcp.services.profiles import ProfileService
from beancount_mcp.services.views import ViewService


def get_ledger_service(request: Request) -> LedgerService:
    return request.app.state.ledger_service


def get_change_service(request: Request) -> ChangeService:
    return request.app.state.change_service


def get_action_service(request: Request) -> ActionService:
    return request.app.state.action_service


def get_profile_service(request: Request) -> ProfileService:
    return request.app.state.profile_service


def get_view_service(request: Request) -> ViewService:
    return request.app.state.view_service


def get_import_service(request: Request) -> ImportService:
    return request.app.state.import_service


def get_receipt_service(request: Request) -> ReceiptService:
    return request.app.state.receipt_service


def get_reconciliation_service(request: Request) -> ReconciliationService:
    return request.app.state.reconciliation_service


def get_agent_service(request: Request) -> AgentService:
    return request.app.state.agent_service


def get_caller(
    request: Request,
    actor: Annotated[str | None, Header(alias="X-Actor")] = None,
    client_id: Annotated[str | None, Header(alias="X-Client-Id")] = None,
    session_id: Annotated[str | None, Header(alias="X-Session-Id")] = None,
    approval: Annotated[str | None, Header(alias="X-Approval-Token")] = None,
) -> Caller:
    """Who is calling, decided conservatively.

    A request that names no actor is treated as a program rather than the person, and calling itself the person takes
    the approval token when one is configured (`BEANCOUNT_MCP_APPROVAL_TOKEN`): otherwise the bearer token alone would be
    enough to approve what an agent proposed, which is the one decision that has to stay human.
    """
    named = (actor or "").strip().lower()
    if not named:
        named = "agent"
    if named not in ("user", "agent"):
        raise HTTPException(http_status.HTTP_400_BAD_REQUEST, "X-Actor must be user or agent")
    if named == "user":
        expected = getattr(request.app.state.settings, "approval_token", None)
        if expected is not None and not (
            approval is not None and hmac.compare_digest(approval, expected.get_secret_value())
        ):
            raise HTTPException(
                http_status.HTTP_403_FORBIDDEN,
                "identifying as the user needs the approval token in the X-Approval-Token header",
            )
    return Caller(actor=cast(Literal["user", "agent"], named), client_id=client_id, session_id=session_id)


LedgerServiceDep = Annotated[LedgerService, Depends(get_ledger_service)]
ChangeServiceDep = Annotated[ChangeService, Depends(get_change_service)]
ActionServiceDep = Annotated[ActionService, Depends(get_action_service)]
ProfileServiceDep = Annotated[ProfileService, Depends(get_profile_service)]
ViewServiceDep = Annotated[ViewService, Depends(get_view_service)]
ImportServiceDep = Annotated[ImportService, Depends(get_import_service)]
ReceiptServiceDep = Annotated[ReceiptService, Depends(get_receipt_service)]
ReconciliationServiceDep = Annotated[ReconciliationService, Depends(get_reconciliation_service)]
AgentServiceDep = Annotated[AgentService, Depends(get_agent_service)]
CallerDep = Annotated[Caller, Depends(get_caller)]

ExpectedVersion = Annotated[
    str | None,
    Header(
        alias="If-Match",
        description="Ledger version the caller last saw; the write is refused if the ledger has moved on.",
    ),
]
