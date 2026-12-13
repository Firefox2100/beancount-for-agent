import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from beancount_mcp.api.auth import BearerTokenMiddleware
from beancount_mcp.api.body_limit import BodyLimitMiddleware, body_cap
from beancount_mcp.api.routers import guidance as guidance_routes
from beancount_mcp.api.routers import accounts, actions, agent as agent_routes, changes, directives, budgets as budget_routes, goals as goal_routes, receipts as receipt_routes, imports as import_routes, ledgers, recurring as recurring_routes, tax as tax_routes, transactions, views
from beancount_mcp.config import Settings, load_settings
from beancount_mcp.imports import default_importers
from beancount_mcp.imports.registry import ImporterRegistry
from beancount_mcp.ledger import errors
from beancount_mcp.ledger.lock import LedgerBusy
from beancount_mcp.ledger.store import LedgerStore
from beancount_mcp.mcp_server import create_mcp
from beancount_mcp.mcp_server.auth import oidc_provider
from beancount_mcp.recipes import default_registry
from beancount_mcp.recipes.registry import RecipeRegistry
from beancount_mcp.ui import install as install_ui
from beancount_mcp.services.actions import ActionService
from beancount_mcp.services.agent import AgentService
from beancount_mcp.services.changes import ChangeService
from beancount_mcp.services.imports import ImportService
from beancount_mcp.ocr import OcrRegistry, default_ocr
from beancount_mcp.services.receipts import ReceiptAccess, ReceiptService
from beancount_mcp.services.reconciliation import ReconciliationService
from beancount_mcp.services.ledgers import LedgerService
from beancount_mcp.services.profiles import ProfileService
from beancount_mcp.services.reference_rates import ReferenceRateService
from beancount_mcp.services.views import ViewService

_STATUS_BY_ERROR: dict[type[Exception], int] = {
    errors.InvalidLedgerId: 422,
    errors.LedgerNotFound: 404,
    errors.LedgerExists: 409,
    errors.StaleVersion: 412,
    errors.TransactionNotFound: 404,
    errors.NotEditable: 409,
    errors.ChangeNotFound: 404,
    errors.ChangeNotPending: 409,
    errors.ChangeConflict: 409,
    errors.ApprovalRequired: 403,
    errors.VersionRequired: 428,
    errors.RecipeNotFound: 404,
    errors.RecipeError: 422,
    errors.UnsupportedStructure: 409,
    errors.ImportNotFound: 404,
    errors.ImportRefused: 422,
    errors.ReceiptRefused: 422,
    errors.UnsupportedProfile: 409,
    # Another process holds the ledger: not the caller's fault, and retryable.
    LedgerBusy: 503,
}

_log = logging.getLogger("beancount_mcp.api")


def create_app(settings: Settings | None = None, registry: RecipeRegistry | None = None, importers: ImporterRegistry | None = None, ocr: OcrRegistry | None = None) -> FastAPI:
    settings = settings or load_settings()
    store = LedgerStore(settings.data_dir, settings.layout)
    registry = registry or default_registry()
    ledger_service = LedgerService(store, registry, settings.agent_approval_required)
    actions_service = ActionService(store, registry, ledger_service)
    reference_rates = ReferenceRateService(
        settings.data_dir / ".service" / "reference-rates.json",
        settings.reference_rates_enabled,
        settings.reference_rates_url,
        settings.reference_rates_fresh_hours,
        settings.reference_rates_stale_hours,
    )
    view_service = ViewService(store, reference_rates)
    change_service = ChangeService(store, actions_service, settings.agent_approval_required)

    import_service = ImportService(store, ledger_service, change_service, importers or default_importers(), settings.import_max_bytes)
    receipt_service = ReceiptService(
        store, ledger_service, settings.receipts_max_bytes, ocr or default_ocr(),
        ReceiptAccess(text=settings.receipts_ocr_enabled, images=settings.receipts_agent_images),
        settings.receipts_ocr_backend, settings.receipts_max_pages,
    )
    profile_service = ProfileService(store, registry)
    reconciliation_service = ReconciliationService(ledger_service, change_service, import_service)
    agent = AgentService(store, ledger_service, change_service, actions_service, view_service, import_service, receipt_service, profile_service, reconciliation_service)
    mcp_app = mcp_instance = None
    if settings.mcp_enabled:
        mcp_auth = None
        if settings.oidc_enabled:
            assert settings.public_url is not None
            assert settings.oidc_config_url is not None
            assert settings.oidc_client_id is not None
            assert settings.oidc_client_secret is not None
            assert settings.oidc_identity_value is not None
            mcp_auth = oidc_provider(
                config_url=settings.oidc_config_url,
                client_id=settings.oidc_client_id,
                client_secret=settings.oidc_client_secret.get_secret_value(),
                public_url=settings.public_url,
                audience=settings.oidc_audience,
                verify_id_token=settings.oidc_verify_id_token,
                required_scopes=settings.oidc_required_scopes,
                identity_claim=settings.oidc_identity_claim,
                identity_value=settings.oidc_identity_value.get_secret_value(),
                signing_key=(
                    settings.oidc_signing_key.get_secret_value()
                    if settings.oidc_signing_key is not None
                    else None
                ),
                storage_directory=str(settings.data_dir / ".service" / "oauth"),
            )
        mcp = create_mcp(
            agent,
            settings.mcp_raw_transactions,
            receipt_service.access,
            settings.mcp_tool_groups,
            auth=mcp_auth,
            request_approval=settings.mcp_request_approval,
        )
        mcp_app = mcp.http_app(path="/mcp")
        mcp_instance = mcp

    app = FastAPI(title="beancount-mcp", lifespan=mcp_app.lifespan if mcp_app else None)
    app.state.settings = settings
    app.state.mcp = mcp_instance
    app.state.ledger_service = ledger_service
    app.state.action_service = actions_service
    app.state.view_service = view_service
    app.state.reference_rates = reference_rates
    app.state.profile_service = profile_service
    app.state.change_service = change_service
    app.state.import_service = import_service
    app.state.reconciliation_service = reconciliation_service
    app.state.receipt_service = receipt_service
    app.state.agent_service = agent
    app.include_router(ledgers.router)
    app.include_router(accounts.router)
    app.include_router(guidance_routes.router)
    app.include_router(transactions.router)
    app.include_router(directives.router)
    app.include_router(changes.router)
    app.include_router(actions.router)
    app.include_router(views.router)
    app.include_router(import_routes.router)
    app.include_router(budget_routes.router)
    app.include_router(tax_routes.router)
    app.include_router(goal_routes.router)
    app.include_router(receipt_routes.router)
    app.include_router(recurring_routes.router)
    app.include_router(agent_routes.router)

    @app.exception_handler(errors.LedgerStoreError)
    async def store_error(_: Request, exc: errors.LedgerStoreError) -> JSONResponse:
        status = next((code for kind, code in _STATUS_BY_ERROR.items() if isinstance(exc, kind)), 500)
        if status == 500:
            # Nothing here knew what this error is: that is a defect or a disk problem, not a bad request.
            _log.error("unhandled ledger error: %s", exc)
        return JSONResponse({"detail": str(exc), "code": exc.code, **exc.details}, status_code=status)

    @app.exception_handler(errors.ChangeRejected)
    async def change_rejected(_: Request, exc: errors.ChangeRejected) -> JSONResponse:
        detail = {"detail": str(exc), "code": exc.code, "errors": [error.model_dump() for error in exc.errors]}
        return JSONResponse(detail, status_code=422)

    @app.exception_handler(LedgerBusy)
    async def ledger_busy(_: Request, exc: LedgerBusy) -> JSONResponse:
        return JSONResponse({"detail": str(exc), "code": "ledger_busy"}, status_code=503)

    token = settings.auth_token.get_secret_value() if settings.auth_token is not None else None
    install_ui(app, token)
    if mcp_app is not None:
        app.mount("/", mcp_app)
    if token is not None:
        oauth_prefixes = (
            "/mcp",
            "/.well-known",
            "/authorize",
            "/token",
            "/register",
            "/revoke",
            "/auth",
            "/consent",
        ) if settings.oidc_enabled else ()
        app.add_middleware(
            BearerTokenMiddleware,
            token=token,
            exempt_prefix="/ui",
            exempt_prefixes=oauth_prefixes,
        )
    # Added last, so it is the outermost layer: an over-large body is refused before a handler (or a parser) sees it,
    # and before the token check reads anything more than the headers.
    app.add_middleware(BodyLimitMiddleware, limit=body_cap(settings.import_max_bytes, settings.receipts_max_bytes))
    return app
