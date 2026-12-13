import re
import asyncio
import datetime as dt
import hmac
import hashlib
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import quote, urlencode, urlparse

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from jinja2 import pass_context
from markupsafe import Markup
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from beancount_mcp.ledger.errors import LedgerStoreError
from beancount_mcp.models.analytics import BreakdownRequest, Sample
from beancount_mcp.models.debt import DebtPlanRequest
from beancount_mcp.models.forecast import ForecastRequest, OneOff
from beancount_mcp.models import (
    AccountDetails,
    AccountProfile,
    Caller,
    ChangeStatus,
    Pool,
    SetAccountDetails,
)
from beancount_mcp.ledger.recurring import slug
from beancount_mcp.models.budgets import Budget
from beancount_mcp.models.tax import TaxMark
from beancount_mcp.models.common import Amount
from beancount_mcp.models.goals import Goal
from beancount_mcp.models.recurring import Recurring
from beancount_mcp.models.details import DETAIL_FIELDS, SENSITIVE_FIELDS
from beancount_mcp.ui import i18n
from beancount_mcp.ui.i18n import gettext_, ngettext_
from beancount_mcp.ui.labels import _N, cadence, label
from beancount_mcp.ui.present import describe, grouped, held, line_chart
from beancount_mcp.ui.session import COOKIE, SESSION_SECONDS, UiAuth

USER = Caller(actor="user", client_id="ui")
TEMPLATES = Jinja2Templates(directory=Path(__file__).parent / "templates")
TEMPLATES.env.finalize = lambda value: i18n.translate(value) if type(value) is str else value  # text the services wrote through messages.say
TEMPLATES.env.add_extension("jinja2.ext.i18n")
def _translated(values: dict) -> dict:
    return {name: i18n.translate(value) if type(value) is str else value for name, value in values.items()}


@pass_context
def _gettext(context, string: str, **variables):
    """Jinja's newstyle `_()`, which also translates the values that are text a service wrote (messages.say)."""
    result = i18n.gettext_(string)
    return (Markup(result) if context.eval_ctx.autoescape else result) % _translated(variables)


@pass_context
def _ngettext(context, singular: str, plural: str, num: int, **variables):
    variables.setdefault("num", num)
    result = i18n.ngettext_(singular, plural, num)
    return (Markup(result) if context.eval_ctx.autoescape else result) % _translated(variables)


TEMPLATES.env.install_gettext_callables(i18n.gettext_, i18n.ngettext_, newstyle=True)
TEMPLATES.env.globals.update(gettext=_gettext, ngettext=_ngettext, _=_gettext)
TEMPLATES.env.filters["num"] = grouped
TEMPLATES.env.filters["held"] = held
TEMPLATES.env.filters["label"] = label
TEMPLATES.env.filters["cadence"] = cadence
ROOTS = ("Assets", "Liabilities", "Equity", "Income", "Expenses")

DETAIL_LABELS = {
    "bank_name": _N("Bank"),
    "account_holder": _N("Account holder"),
    "branch": _N("Branch"),
    "sort_code": _N("Sort code"),
    "account_number": _N("Account number"),
    "routing_number": _N("Routing number (US)"),
    "iban": _N("IBAN"),
    "swift_bic": _N("SWIFT / BIC"),
    "card_number": _N("Card number"),
    "card_holder": _N("Name on card"),
    "card_expiry": _N("Card expiry (MM/YY)"),
}
PROFILE_ACCOUNT_FIELDS = ("autopay_from", "unbilled_account", "interest_account", "cash_account", "gains_account")


class LoginRequired(Exception):
    def __init__(self, next_path: str):
        self.next_path = next_path


def _auth(request: Request) -> UiAuth:
    return request.app.state.ui_auth


async def session(request: Request) -> str | None:
    auth = _auth(request)
    cookie = request.cookies.get(COOKIE)
    if not auth.valid(cookie):
        raise LoginRequired(request.url.path)
    return cookie


async def checked_form(request: Request, cookie: str | None = Depends(session)) -> dict[str, str]:
    """The posted form, once it is known to come from a page this service served."""
    return _verified(request, cookie, await request.form())[0]


def _verified(request: Request, cookie: str | None, form) -> tuple[dict[str, str], dict]:
    """The text fields of a form, and its files, after the origin and CSRF checks."""
    origin = request.headers.get("origin")
    if origin and urlparse(origin).netloc != request.headers.get("host"):
        raise HTTPException(403, gettext_("cross-site request refused"))
    fields = {key: str(value) for key, value in form.items() if isinstance(value, str)}
    if not _matches(fields.get("csrf", ""), _auth(request).csrf_token(cookie)):
        raise HTTPException(403, gettext_("this page has expired, reload it and try again"))
    return fields, {key: value for key, value in form.items() if not isinstance(value, str)}


def _matches(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


async def render(request: Request, template: str, status_code: int = 200, **context) -> HTMLResponse:
    auth = _auth(request)
    cookie = request.cookies.get(COOKIE)
    found = re.match(r"/ui/ledgers/([^/]+)", request.url.path)
    context.setdefault("nav_ledger", context.get("ledger") or (found.group(1) if found else None))
    context.setdefault("flash", request.query_params.get("flash"))
    context.setdefault("flash_kind", request.query_params.get("kind", "ok"))
    # Jinja renders in the constructor, which is request work that must not hold the event loop: every page loads the
    # whole context (accounts, balances, a description per row) and template rendering is CPU-bound.
    return await run_in_threadpool(
        TEMPLATES.TemplateResponse,
        request,
        template,
        {"csrf": auth.csrf_token(cookie), "login_enabled": auth.enabled, "languages": i18n.LANGUAGES, "language": i18n.current(), "html_lang": i18n.HTML_LANG[i18n.current()], **context},
        status_code=status_code,
    )


def back(path: str, message: str, kind: str = "ok") -> RedirectResponse:
    return RedirectResponse(f"{path}?{urlencode({'flash': message, 'kind': kind})}", status_code=303)


def _safe_next(path: str | None) -> str:
    return path if path and path.startswith("/ui") and not path.startswith("//") else "/ui/"


def _problem(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return "; ".join(
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}" if error["loc"] else error["msg"]
            for error in exc.errors()
        )
    return i18n.translate(str(exc))


def _services(request: Request):
    state = request.app.state
    return state.ledger_service, state.change_service, state.profile_service


router = APIRouter(prefix="/ui", include_in_schema=False)
protected = APIRouter(dependencies=[Depends(session)])


@router.post("/language")
async def set_language(request: Request):
    """Remember the language in a cookie. It carries no secret, so it needs no sign-in or CSRF token."""
    origin = request.headers.get("origin")
    if origin and urlparse(origin).netloc != request.headers.get("host"):
        raise HTTPException(403, gettext_("cross-site request refused"))
    form = await request.form()
    chosen = str(form.get("language", ""))
    response = RedirectResponse(_safe_next(str(form.get("next", ""))), status_code=303)
    if chosen in i18n.LANGUAGES:
        response.set_cookie(i18n.COOKIE, chosen, max_age=365 * 24 * 3600, path="/ui", httponly=True, samesite="strict",
                            secure=request.url.scheme == "https")
    return response


@router.get("/login")
async def login_page(request: Request, next: str | None = None):
    if not _auth(request).enabled:
        return RedirectResponse("/ui/", status_code=303)
    return await render(request, "login.html", next=_safe_next(next))


@router.post("/login")
async def login(request: Request):
    auth = _auth(request)
    form = {key: str(value) for key, value in (await request.form()).items()}
    origin = request.headers.get("origin")
    if origin and urlparse(origin).netloc != request.headers.get("host"):
        raise HTTPException(403, gettext_("cross-site request refused"))
    if not auth.token_matches(form.get("token", "")):
        await asyncio.sleep(0.5)
        return await render(request, "login.html", status_code=401, next=_safe_next(form.get("next")),
                      flash=gettext_("That is not the service token."), flash_kind="error")
    response = RedirectResponse(_safe_next(form.get("next")), status_code=303)
    response.set_cookie(COOKIE, auth.issue(), max_age=SESSION_SECONDS, httponly=True, samesite="strict",
                        path="/ui", secure=request.url.scheme == "https")
    return response


@router.post("/logout")
async def logout(form: dict = Depends(checked_form)):
    response = RedirectResponse("/ui/login", status_code=303)
    response.delete_cookie(COOKIE, path="/ui")
    return response


@router.get("")
async def bare_root():
    return RedirectResponse("/ui/", status_code=307)


@protected.get("/")
async def inbox(request: Request):
    ledgers, changes, _ = _services(request)
    groups = []
    for info in await ledgers.list_ledgers():
        pending = await changes.list(info.id, ChangeStatus.PENDING)
        groups.append({
            "id": info.id,
            "changes": [{"change": c, "blocks": describe(c.operation)} for c in sorted(pending, key=lambda c: c.created_at)],
        })
    return await render(request, "inbox.html", nav_ledger=groups[0]["id"] if groups else None, groups=groups, total=sum(len(g["changes"]) for g in groups))


@protected.post("/ledgers/{ledger}/changes/{change_id}/{verb}")
async def resolve(request: Request, ledger: str, change_id: str, verb: str, form: dict = Depends(checked_form)):
    _, changes, _ = _services(request)
    if verb not in ("approve", "reject"):
        raise HTTPException(404)
    note = form.get("note", "").strip() or None
    try:
        await (changes.approve if verb == "approve" else changes.reject)(ledger, change_id, note, USER)
    except LedgerStoreError as exc:
        return back("/ui/", (gettext_("Could not approve %(id)s: %(error)s") if verb == "approve" else gettext_("Could not reject %(id)s: %(error)s")) % {"id": change_id, "error": _problem(exc)}, "error")
    return back("/ui/", (gettext_("Approved %(id)s.") if verb == "approve" else gettext_("Rejected %(id)s.")) % {"id": change_id})


@protected.get("/ledgers/{ledger}/receipts")
async def receipts_page(request: Request, ledger: str):
    ledgers, _, _ = _services(request)
    service = request.app.state.receipt_service
    recent = (await ledgers.list_transactions(ledger, limit=100_000)).items[-40:]
    return await render(request, "receipts.html", ledger=ledger, items=await service.listing(ledger), recent=list(reversed(recent)), access=service.access)


@protected.post("/ledgers/{ledger}/receipts")
async def upload_receipt(request: Request, ledger: str, cookie: str | None = Depends(session)):
    fields, files = _verified(request, cookie, await request.form())
    service = request.app.state.receipt_service
    path = f"/ui/ledgers/{ledger}/receipts"
    upload = files.get("file")
    if upload is None or not getattr(upload, "filename", ""):
        return back(path, gettext_("Choose a receipt first."), "error")
    try:
        receipt = await service.upload(ledger, upload.filename, await upload.read(service.max_bytes + 1), USER)
        if fields.get("transaction"):
            await service.attach(ledger, fields["transaction"], receipt.path, USER)
    except LedgerStoreError as exc:
        return back(path, _problem(exc), "error")
    return back(path, (gettext_("Stored %(name)s and linked it.") if fields.get("transaction") else gettext_("Stored %(name)s.")) % {"name": receipt.name})


@protected.post("/ledgers/{ledger}/receipts/attach")
async def attach_receipt(request: Request, ledger: str, form: dict = Depends(checked_form)):
    path = f"/ui/ledgers/{ledger}/receipts"
    try:
        await request.app.state.receipt_service.attach(ledger, form.get("transaction", ""), form.get("path", ""), USER)
    except LedgerStoreError as exc:
        return back(path, _problem(exc), "error")
    return back(path, gettext_("Linked."))


@protected.post("/ledgers/{ledger}/receipts/delete")
async def delete_receipt(request: Request, ledger: str, form: dict = Depends(checked_form)):
    path = f"/ui/ledgers/{ledger}/receipts"
    try:
        await request.app.state.receipt_service.delete(ledger, form.get("path", ""), USER)
    except LedgerStoreError as exc:
        return back(path, _problem(exc), "error")
    return back(path, gettext_("Removed. The file is in the ledger's trash folder."))


@protected.get("/ledgers/{ledger}/receipts/file")
async def receipt_file(request: Request, ledger: str, path: str):
    try:
        content, media_type = await request.app.state.receipt_service.file(ledger, path)
    except LedgerStoreError as exc:
        raise HTTPException(404, _problem(exc)) from None
    return Response(content, media_type=media_type, headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"})


@protected.get("/ledgers/{ledger}/goals")
async def goals_page(request: Request, ledger: str):
    ledgers, _, _ = _services(request)
    accounts = sorted({":".join(a.name.split(":")[:depth]) for a in await ledgers.list_accounts(ledger)
                       if a.close_date is None and a.name.startswith("Assets") for depth in (2, len(a.name.split(":")))})
    return await render(request, "goals.html", ledger=ledger, items=await request.app.state.view_service.goals(ledger), accounts=accounts)


@protected.post("/ledgers/{ledger}/goals")
async def add_goal(request: Request, ledger: str, form: dict = Depends(checked_form)):
    _, _, profiles = _services(request)
    path = f"/ui/ledgers/{ledger}/goals"
    try:
        currency = form.get("currency", "").strip().upper()
        monthly = _text(form, "monthly")
        goal = Goal(
            title=form.get("title", "").strip(),
            accounts=[name.strip() for name in form.get("accounts", "").replace("\n", ",").split(",") if name.strip()],
            target=Amount(number=Decimal(form.get("target", "").strip() or "0"), currency=currency),
            by=_text(form, "by"), monthly=Amount(number=Decimal(monthly), currency=currency) if monthly else None,
        )
        if not goal.title:
            raise ValueError("give it a title")
        await profiles.set_goal(ledger, slug(goal.title), goal, USER)
    except (ValidationError, LedgerStoreError, InvalidOperation, ValueError) as exc:
        return back(path, _problem(exc), "error")
    return back(path, gettext_("Saved %(title)s.") % {"title": goal.title})


@protected.post("/ledgers/{ledger}/goals/{goal}/delete")
async def delete_goal(request: Request, ledger: str, goal: str, form: dict = Depends(checked_form)):
    _, _, profiles = _services(request)
    await profiles.set_goal(ledger, goal, None, USER)
    return back(f"/ui/ledgers/{ledger}/goals", gettext_("Removed."))


@protected.get("/ledgers/{ledger}/budgets")
async def budgets_page(request: Request, ledger: str):
    ledgers, _, _ = _services(request)
    views = request.app.state.view_service
    groups = sorted({":".join(a.name.split(":")[:depth]) for a in await ledgers.list_accounts(ledger)
                     if a.close_date is None and a.name.startswith("Expenses") for depth in (1, 2, len(a.name.split(":")))})
    return await render(request, "budgets.html", ledger=ledger, today_ordinal=dt.date.today().toordinal(), items=await views.budgets(ledger), groups=groups,
                  suggestions=await views.budget_suggestions(ledger))


@protected.post("/ledgers/{ledger}/budgets")
async def add_budget(request: Request, ledger: str, form: dict = Depends(checked_form)):
    _, _, profiles = _services(request)
    path = f"/ui/ledgers/{ledger}/budgets"
    try:
        budget = Budget(
            account=form.get("account", "").strip(),
            amount=Amount(number=Decimal(form.get("number", "").strip() or "0"), currency=form.get("currency", "").strip().upper()),
            every=form.get("every", "month"), start_day=int(form.get("start_day") or 1),
        )
        await profiles.set_budget(ledger, slug(budget.account.removeprefix("Expenses:").removeprefix("Expenses") or "expenses"), budget, USER)
    except (ValidationError, LedgerStoreError, InvalidOperation, ValueError) as exc:
        return back(path, _problem(exc), "error")
    return back(path, gettext_("Saved the budget for %(account)s.") % {"account": budget.account})


@protected.post("/ledgers/{ledger}/budgets/suggestions/{suggestion}")
async def adopt_budget(request: Request, ledger: str, suggestion: str, form: dict = Depends(checked_form)):
    """Adopt a suggested budget. It is looked up again here, so nothing the browser sends is trusted."""
    _, _, profiles = _services(request)
    found = next((s for s in await request.app.state.view_service.budget_suggestions(ledger) if s.id == suggestion), None)
    path = f"/ui/ledgers/{ledger}/budgets"
    if found is None:
        return back(path, gettext_("That suggestion is gone."), "error")
    await profiles.set_budget(ledger, found.id, found.budget, USER)
    return back(path, gettext_("Added a budget for %(account)s.") % {"account": found.budget.account})


@protected.post("/ledgers/{ledger}/budgets/{budget}/delete")
async def delete_budget(request: Request, ledger: str, budget: str, form: dict = Depends(checked_form)):
    _, _, profiles = _services(request)
    await profiles.set_budget(ledger, budget, None, USER)
    return back(f"/ui/ledgers/{ledger}/budgets", gettext_("Removed."))


@protected.get("/ledgers/{ledger}/reports")
async def reports_page(request: Request, ledger: str, start: str = "", end: str = "", interval: str = "month", compare: str = "", account: str = ""):
    """Income and expenses over a period, from the same view the agent's report tool reads."""
    try:
        first = dt.date.fromisoformat(start) if start else None
        last = dt.date.fromisoformat(end) if end else None
        report = await request.app.state.view_service.income_statement(
            ledger, first, last, None, account.strip() or None, interval if interval in ("week", "month") else None, compare == "on",
        )
        problem = None
    except (ValueError, LedgerStoreError) as exc:
        report, problem = None, _problem(exc)
    today = dt.date.today()
    last_month_end = today.replace(day=1) - dt.timedelta(days=1)
    presets = [
        (gettext_("This month"), today.replace(day=1), today), (gettext_("Last month"), last_month_end.replace(day=1), last_month_end),
        (gettext_("Last 90 days"), today - dt.timedelta(days=89), today), (gettext_("This year"), today.replace(month=1, day=1), today),
    ]
    return await render(request, "reports.html", ledger=ledger, report=report, problem=problem, presets=presets,
                  form={"start": start or (report.start.isoformat() if report else ""), "end": end or (report.end.isoformat() if report else ""),
                        "interval": interval, "compare": compare == "on", "account": account})


def analytics_presets() -> dict:
    """Ready-made comparisons, worded in the request's language (the samples' labels head the result's columns)."""
    return {
        "all": (gettext_("Everything"), []),
        "weeks": (gettext_("First week of the month against the last"), [Sample(label=gettext_("First week"), days=[1, 7]), Sample(label=gettext_("Last week"), days=[-7, -1])]),
        "weekend": (gettext_("Weekdays against weekends"), [Sample(label=gettext_("Weekdays"), weekdays=["mon", "tue", "wed", "thu", "fri"]), Sample(label=gettext_("Weekends"), weekdays=["sat", "sun"])]),
    }


@protected.get("/ledgers/{ledger}/analytics")
async def analytics_page(
    request: Request, ledger: str, preset: str = "all", months: str = "", measure: str = "spending", group_by: str = "account", account: str = "", text: str = "",
):
    """Totals over chosen days: the same breakdown the agent's tool reads."""
    result, problem = None, None
    try:
        available = analytics_presets()
        samples = list(available.get(preset, available["all"])[1])
        if months.strip():
            chosen = [int(m) for m in months.replace(" ", "").split(",") if m]
            samples = [s.model_copy(update={"months": chosen, "label": gettext_("%(label)s, months %(months)s") % {"label": s.label, "months": months}}) for s in samples] or [Sample(label=gettext_("Months %(months)s") % {"months": months}, months=chosen)]
        body = {"measure": measure, "group_by": group_by, "account": account.strip() or None, "text": text.strip() or None}
        result = await request.app.state.view_service.breakdown(ledger, BreakdownRequest(**body, **({"samples": samples} if samples else {})))
    except (ValueError, LedgerStoreError, ValidationError) as exc:
        problem = _problem(exc)
    form = {"preset": preset, "months": months, "measure": measure, "group_by": group_by, "account": account, "text": text}
    return await render(request, "analytics.html", ledger=ledger, result=result, problem=problem, form=form, presets=analytics_presets())


@protected.get("/ledgers/{ledger}/forecast")
async def forecast_page(request: Request, ledger: str, days: int = 90, spend: str = "", on: str = "", buffer: str = "0", label: str = ""):
    """Expected balances over the coming days: the same forecast the agent's tool reads, with an optional payment to test."""
    result, problem = None, None
    try:
        offs = []
        if spend.strip():
            when = dt.date.fromisoformat(on) if on else dt.date.today() + dt.timedelta(days=1)
            probe = await request.app.state.view_service.forecast(ledger, ForecastRequest(horizon_days=1, paths=100))
            offs = [OneOff(date=when, amount=Amount(number=Decimal(spend.strip()), currency=probe.currency), label=label.strip() or None)]
        result = await request.app.state.view_service.forecast(ledger, ForecastRequest(horizon_days=max(1, min(days, 365)), one_offs=offs, buffer=buffer.strip() or "0"))
    except (ValueError, InvalidOperation, LedgerStoreError, ValidationError) as exc:
        problem = _problem(exc)
    chart = None
    if result:
        points = [(0, float(result.starting_balance), float(result.starting_balance), float(result.starting_balance))] + [
            ((b.date - result.start).days, float(b.low), float(b.middle), float(b.high)) for b in result.bands]
        low, high = min(p[1] for p in points), max(p[3] for p in points)
        span = (high - low) or 1.0
        x = lambda d: 16 + 288 * d / max(1, points[-1][0])
        y = lambda v: 128 - 116 * (v - low) / span
        chart = {
            "band": " ".join(f"{x(p[0]):.1f},{y(p[3]):.1f}" for p in points) + " " + " ".join(f"{x(p[0]):.1f},{y(p[1]):.1f}" for p in reversed(points)),
            "middle": " ".join(f"{x(p[0]):.1f},{y(p[2]):.1f}" for p in points), "top": f"{high:,.0f}", "bottom": f"{low:,.0f}",
        }
    return await render(request, "forecast.html", ledger=ledger, result=result, problem=problem, chart=chart,
                  form={"days": days, "spend": spend, "on": on, "buffer": buffer, "label": label})


@protected.get("/ledgers/{ledger}/debt")
async def debt_page(request: Request, ledger: str, budget: str = "", strategy: str = "avalanche"):
    """A payoff plan for loans and cards: the same plan the agent's tool reads."""
    plan, problem = None, None
    try:
        asked = DebtPlanRequest(monthly_budget=budget.strip() or None, strategy=strategy)
        plan = await request.app.state.view_service.debt_plan(ledger, asked)
    except (ValueError, LedgerStoreError) as exc:
        problem = _problem(exc)
    return await render(request, "debt.html", ledger=ledger, plan=plan, problem=problem, form={"budget": budget, "strategy": strategy})


@protected.get("/ledgers/{ledger}/investments")
async def investments_page(request: Request, ledger: str):
    """What is held, at cost and at the latest recorded prices."""
    return await render(request, "investments.html", ledger=ledger, held=await request.app.state.view_service.holdings(ledger))


@protected.get("/ledgers/{ledger}/tax")
async def tax_page(request: Request, ledger: str, year: str = ""):
    """The tax summary and how accounts are marked for it. The summary is the one the agent's tool reads."""
    ledgers, _, _ = _services(request)
    views = request.app.state.view_service
    settings = await views.tax_settings(ledger)
    try:
        summary, problem = await views.tax_summary(ledger, year.strip() or None), None
    except (ValueError, LedgerStoreError) as exc:
        summary, problem = None, _problem(exc)
    from beancount_mcp.tax.common import mark_for

    rows = []
    for account in await ledgers.list_accounts(ledger):
        root = account.name.split(":")[0]
        if account.close_date is not None or root not in ("Income", "Expenses", "Assets"):
            continue
        own = settings.marks.get(account.name)
        inherited = None if own else mark_for(account.name, settings.marks)
        rows.append({"account": account.name, "root": root, "own": own, "inherited": inherited})
    regime = next(r for r in settings.regimes if r.id == settings.regime)
    kinds = {"Income": [k for k in regime.kinds if k not in ("tax_paid", "tax_advantaged_savings")], "Expenses": ["tax_paid"], "Assets": ["tax_advantaged_savings"]}
    from beancount_mcp.models.tax import KIND_HELP

    held = await views.holdings(ledger)
    return await render(request, "tax.html", ledger=ledger, held=held, summary=summary, problem=problem, settings=settings, regime=regime, rows=rows, kinds=kinds, help=KIND_HELP, year=year)


@protected.post("/ledgers/{ledger}/tax/marks")
async def set_tax_mark(request: Request, ledger: str, form: dict = Depends(checked_form)):
    _, _, profiles = _services(request)
    path = f"/ui/ledgers/{ledger}/tax"
    account, kind = form.get("account", "").strip(), form.get("kind", "").strip()
    try:
        await profiles.set_tax_mark(ledger, account, TaxMark(kind=kind) if kind else None, USER)
    except (ValidationError, LedgerStoreError, ValueError) as exc:
        return back(path, _problem(exc), "error")
    return back(path, (gettext_("Marked %(account)s.") if kind else gettext_("Cleared the mark on %(account)s.")) % {"account": account})


@protected.post("/ledgers/{ledger}/tax/regime")
async def set_tax_regime(request: Request, ledger: str, form: dict = Depends(checked_form)):
    _, _, profiles = _services(request)
    path = f"/ui/ledgers/{ledger}/tax"
    try:
        await profiles.set_tax_regime(ledger, form.get("regime", "").strip(), USER)
    except (LedgerStoreError, ValueError) as exc:
        return back(path, _problem(exc), "error")
    return back(path, gettext_("Changed the tax rules."))


@protected.get("/ledgers/{ledger}/recurring")
async def recurring_page(request: Request, ledger: str):
    ledgers, _, _ = _services(request)
    views = request.app.state.view_service
    accounts = sorted(a.name for a in await ledgers.list_accounts(ledger) if a.close_date is None)
    return await render(request, "recurring.html", ledger=ledger, accounts=accounts,
                  items=await views.recurring(ledger, 30, 60), suggestions=await views.recurring_suggestions(ledger))


@protected.post("/ledgers/{ledger}/recurring")
async def add_recurring(request: Request, ledger: str, form: dict = Depends(checked_form)):
    _, _, profiles = _services(request)
    path = f"/ui/ledgers/{ledger}/recurring"
    try:
        item = Recurring(
            title=form.get("title", "").strip(), from_account=form.get("from_account", ""), to_account=form.get("to_account", ""),
            amount=Amount(number=Decimal(form.get("number", "").strip() or "0"), currency=form.get("currency", "").strip().upper()),
            every=form.get("every", "month"), interval=int(form.get("interval") or 1), start=form.get("start", ""),
            end=_text(form, "end"), payee=_text(form, "payee"), variable=form.get("variable") == "on",
        )
        if not item.title:
            raise ValueError("give it a title")
        await profiles.set_recurring(ledger, slug(item.title), item, USER)
    except (ValidationError, LedgerStoreError, InvalidOperation, ValueError) as exc:
        return back(path, _problem(exc), "error")
    return back(path, gettext_("Saved %(title)s.") % {"title": item.title})


@protected.post("/ledgers/{ledger}/recurring/suggestions/{suggestion}")
async def adopt_suggestion(request: Request, ledger: str, suggestion: str, form: dict = Depends(checked_form)):
    """Adopt a pattern found in the history. It is looked up again here, so nothing the browser sends is trusted."""
    _, _, profiles = _services(request)
    found = next((s for s in await request.app.state.view_service.recurring_suggestions(ledger) if s.id == suggestion), None)
    path = f"/ui/ledgers/{ledger}/recurring"
    if found is None:
        return back(path, gettext_("That pattern is no longer in the history."), "error")
    await profiles.set_recurring(ledger, found.id, found.recurring, USER)
    return back(path, gettext_("Added %(title)s.") % {"title": found.recurring.title})


@protected.post("/ledgers/{ledger}/recurring/{item}/delete")
async def delete_recurring(request: Request, ledger: str, item: str, form: dict = Depends(checked_form)):
    _, _, profiles = _services(request)
    await profiles.set_recurring(ledger, item, None, USER)
    return back(f"/ui/ledgers/{ledger}/recurring", gettext_("Removed."))


@protected.get("/ledgers/{ledger}/imports")
async def imports_page(request: Request, ledger: str):
    ledgers, _, _ = _services(request)
    service = request.app.state.import_service
    accounts = sorted(a.name for a in await ledgers.list_accounts(ledger)
                      if a.close_date is None and a.name.split(":")[0] in ("Assets", "Liabilities"))
    return await render(request, "imports.html", ledger=ledger, items=await service.summaries(ledger), accounts=accounts, formats=service.formats())


@protected.post("/ledgers/{ledger}/imports")
async def upload_import(request: Request, ledger: str, cookie: str | None = Depends(session)):
    fields, files = _verified(request, cookie, await request.form())
    service = request.app.state.import_service
    path = f"/ui/ledgers/{ledger}/imports"
    upload = files.get("file")
    if upload is None or not getattr(upload, "filename", ""):
        return back(path, gettext_("Choose a statement file first."), "error")
    try:
        data = await upload.read(service.max_bytes + 1)
        created = await service.upload(ledger, fields.get("account", ""), upload.filename, data, fields.get("format") or None, USER)
    except LedgerStoreError as exc:
        return back(path, _problem(exc), "error")
    return back(path, ngettext_("Read %(n)s transaction from %(file)s. Ask the agent to propose it.", "Read %(n)s transactions from %(file)s. Ask the agent to propose them.", sum(len(c.statement.lines) for c in created)) % {"n": sum(len(c.statement.lines) for c in created), "file": upload.filename})


@protected.get("/ledgers/{ledger}/imports/{import_id}")
async def import_page(request: Request, ledger: str, import_id: str):
    try:
        review = await request.app.state.reconciliation_service.review(ledger, import_id, False, 2000)
    except LedgerStoreError as exc:
        raise HTTPException(404, _problem(exc)) from None
    return await render(request, "import.html", ledger=ledger, review=review)


@protected.post("/ledgers/{ledger}/imports/{import_id}/reconcile")
async def reconcile(request: Request, ledger: str, import_id: str, form: dict = Depends(checked_form)):
    """Mark what the statement confirms as cleared, and with the box ticked assert its closing balance."""
    path = f"/ui/ledgers/{ledger}/imports/{import_id}"
    try:
        await request.app.state.reconciliation_service.complete(ledger, import_id, form.get("assert") == "on", USER)
    except LedgerStoreError as exc:
        return back(path, _problem(exc), "error")
    return back(path, gettext_("Marked cleared. The closing balance is asserted.") if form.get("assert") == "on" else gettext_("Marked cleared."))


@protected.post("/ledgers/{ledger}/imports/{import_id}/delete")
async def delete_import(request: Request, ledger: str, import_id: str, form: dict = Depends(checked_form)):
    try:
        await request.app.state.import_service.delete(ledger, import_id, USER)
    except LedgerStoreError as exc:
        return back(f"/ui/ledgers/{ledger}/imports", _problem(exc), "error")
    return back(f"/ui/ledgers/{ledger}/imports", gettext_("Statement removed."))


def _total(held_by_currency: dict[str, Decimal], base: str | None, rates: dict[str, str]) -> str:
    """One line for a root: its base-currency total when every currency has a rate, else each currency as held."""
    if base and held_by_currency and all(c == base or c in rates for c in held_by_currency):
        value = sum((number * (1 if c == base else Decimal(rates[c])) for c, number in held_by_currency.items()), Decimal(0))
        return f"≈ {grouped(f'{value:.2f}')} {base}"
    return held({c: n for c, n in held_by_currency.items()})


@protected.get("/ledgers/{ledger}/overview")
async def overview(request: Request, ledger: str, interval: str = "month"):
    """The same overview as the DeepSeek Harness dock: position, what is due, and every account with its balance."""
    ledgers, _, _ = _services(request)
    views = request.app.state.view_service
    interval = interval if interval in ("week", "month") else "month"
    accounts = [a for a in await ledgers.list_accounts(ledger) if a.close_date is None]
    balances = {b.account: b.balances for b in await ledgers.balances(ledger, None)}
    due = await views.due(ledger, None, None)
    scheduled = [item for item in await views.recurring(ledger, 14, 45) if item.occurrences]
    watched = [b for b in await views.budgets(ledger) if b.state != "ok"]
    findings = await views.checks(ledger, 45)
    try:
        position, problem = await views.financial_position(ledger, interval, 12), None
    except Exception as exc:  # the valuation is optional; the rest of the page must still show
        position, problem = None, _problem(exc)
    rates = position.rates if position else {}
    base = position.base_currency if position else None
    roots = []
    for root in ROOTS:
        rows = [a for a in accounts if a.name == root or a.name.startswith(f"{root}:")]
        if not rows:
            continue
        sums: dict[str, Decimal] = {}
        for account in rows:
            for currency, number in balances.get(account.name, {}).items():
                sums[currency] = sums.get(currency, Decimal(0)) + Decimal(number)
        roots.append({
            "name": root, "total": _total(sums, base, rates),
            "rows": [{"name": a.name, "short": a.name[len(root) + 1:], "type": a.type, "bank": a.details.get("bank_name"),
                      "held": held(balances.get(a.name, {}))} for a in rows],
        })
    chart = line_chart(position.points, ("assets", "liabilities", "net")) if position else {}
    return await render(request, "overview.html", ledger=ledger, interval=interval, position=position, problem=problem,
                  chart=chart, roots=roots, due=due, scheduled=scheduled, watched=watched, findings=findings, latest=position.points[-1] if position and position.points else None)


@protected.post("/ledgers/{ledger}/reference-rates/refresh")
async def refresh_rates(request: Request, ledger: str, form: dict = Depends(checked_form)):
    status = await request.app.state.view_service.refresh_reference_rates(ledger)
    return back(f"/ui/ledgers/{ledger}/overview", gettext_("Reference rates: %(state)s.") % {"state": label(status.state)})


@protected.get("/ledgers/{ledger}/history")
async def history(request: Request, ledger: str):
    _, changes, _ = _services(request)
    resolved = [c for c in await changes.list(ledger, None) if c.status != ChangeStatus.PENDING]
    resolved.sort(key=lambda c: c.resolved_at or c.created_at, reverse=True)
    return await render(request, "history.html", ledger=ledger,
                  items=[{"change": c, "blocks": describe(c.operation)} for c in resolved[:50]])


@protected.get("/ledgers/{ledger}/accounts")
async def accounts(request: Request, ledger: str):
    ledgers, _, _ = _services(request)
    status = await ledgers.get_ledger(ledger)
    listed = [a for a in await ledgers.list_accounts(ledger) if a.close_date is None]
    view = await request.app.state.profile_service.get(ledger)
    rules = sorted(view.profile.preferences.items())
    return await render(request, "accounts.html", ledger=ledger, accounts=listed, errors=status.errors, rules=rules)


@protected.post("/ledgers/{ledger}/preferences")
async def save_preference(request: Request, ledger: str, form: dict = Depends(checked_form)):
    """Add, change or (with remove) delete one standing rule for agents."""
    path = f"/ui/ledgers/{ledger}/accounts"
    rule_id = (form.get("id") or "").strip()
    if not rule_id:
        rule_id = re.sub(r"[^a-z0-9_]+", "_", (form.get("text") or "").lower()).strip("_")[:40] or "rule"
        rule_id = rule_id if rule_id[0].isalpha() else f"rule_{rule_id}"
    value = None if form.get("remove") else {"text": form.get("text", "")}
    try:
        await request.app.state.profile_service.set_item(ledger, "preference", rule_id, value, USER)
    except LedgerStoreError as exc:
        return back(path, _problem(exc), "error")
    return back(path, gettext_("Rule removed.") if value is None else gettext_("Rule saved. Agents will follow it."))


@protected.get("/ledgers/{ledger}/accounts/{account}")
async def account_page(request: Request, ledger: str, account: str):
    ledgers, _, profiles = _services(request)
    info = next((a for a in await ledgers.list_accounts(ledger) if a.name == account), None)
    if info is None:
        raise HTTPException(404, gettext_("no such account"))
    view = await profiles.get(ledger)
    open_names = sorted(a.name for a in await ledgers.list_accounts(ledger) if a.close_date is None)
    return await render(
        request, "account.html", ledger=ledger, info=info,
        fields=[(name, gettext_(DETAIL_LABELS[name]), name in SENSITIVE_FIELDS) for name in DETAIL_FIELDS],
        profile=view.profile.accounts.get(account, AccountProfile()), profile_version=view.version,
        details_sha256=_details_hash(info.details),
        warnings=[w for w in view.warnings if w.startswith(account)], pools=sorted(view.profile.pools),
        account_fields=PROFILE_ACCOUNT_FIELDS, open_names=open_names,
        aliases=list(view.profile.aliases[account].names) if account in view.profile.aliases else [],
    )


@protected.post("/ledgers/{ledger}/accounts/{account}/aliases")
async def save_aliases(request: Request, ledger: str, account: str, form: dict = Depends(checked_form)):
    """The other names the user calls this account by, separated by commas. Empty removes them."""
    path = f"/ui/ledgers/{ledger}/accounts/{quote(account)}"
    names = [name.strip() for name in re.split(r"[,，、]", form.get("names", "")) if name.strip()]
    try:
        await request.app.state.profile_service.set_item(ledger, "aliases", account, {"names": names} if names else None, USER)
    except LedgerStoreError as exc:
        return back(path, _problem(exc), "error")
    return back(path, gettext_("Names saved.") if names else gettext_("Names removed."))


@protected.post("/ledgers/{ledger}/accounts/{account}/details")
async def save_details(request: Request, ledger: str, account: str, form: dict = Depends(checked_form)):
    ledgers, _, _ = _services(request)
    path = f"/ui/ledgers/{ledger}/accounts/{quote(account)}"
    info = next((a for a in await ledgers.list_accounts(ledger) if a.name == account), None)
    if info is None:
        raise HTTPException(404, gettext_("no such account"))
    shown = form.get("details_sha256", "")
    if shown and shown != _details_hash(info.details):
        return back(path, gettext_(
            "Another change saved these bank details meanwhile. Reload the page and try again."), "error")
    changed, cleared = {}, []
    for name in DETAIL_FIELDS:
        new, old = form.get(name, "").strip(), info.details.get(name, "")
        if new == old:
            continue
        if new:
            changed[name] = new
        else:
            cleared.append(name)
    if not changed and not cleared:
        return back(path, gettext_("Nothing changed."))
    try:
        operation = SetAccountDetails(account=account, set=AccountDetails(**changed), clear=cleared)
        await ledgers.apply(ledger, operation, USER, None)
    except (ValidationError, LedgerStoreError) as exc:
        return back(path, _problem(exc), "error")
    return back(path, gettext_("Bank details saved."))


def _text(form: dict, name: str) -> str | None:
    return form.get(name, "").strip() or None


def _details_hash(details: dict[str, str]) -> str:
    """The fingerprint the bank-details form was rendered from.

    Fava's editor pins each save to the hash of the text it showed; a save whose
    hash no longer matches is refused instead of overwriting the newer text. The
    same rule applies here with the details as the edited unit: pinning the
    ledger version instead would fail after any concurrent transaction.
    """
    canonical = json.dumps(sorted(details.items()), ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@protected.post("/ledgers/{ledger}/accounts/{account}/profile")
async def save_profile(request: Request, ledger: str, account: str, form: dict = Depends(checked_form)):
    _, _, profiles = _services(request)
    path = f"/ui/ledgers/{ledger}/accounts/{quote(account)}"
    view = await profiles.get(ledger)
    existing = view.profile.accounts.get(account, AccountProfile())
    try:
        values = {name: _text(form, name) for name in
                  ("description", "statement_day", "due_day", "pool", "maturity_date", "interest_rate", *PROFILE_ACCOUNT_FIELDS)}
        updated = AccountProfile(**values, recipes=existing.recipes)
        profile = view.profile.model_copy(update={"accounts": {**view.profile.accounts, account: updated}})
        await profiles.put(ledger, profile, USER, form.get("profile_version") or view.version)
    except (ValidationError, LedgerStoreError) as exc:
        return back(path, _problem(exc), "error")
    return back(path, gettext_("Profile saved."))


@protected.get("/ledgers/{ledger}/pools")
async def pools_page(request: Request, ledger: str):
    _, _, profiles = _services(request)
    view = await profiles.get(ledger)
    rows = [(name, pool.limit.number, pool.limit.currency) for name, pool in sorted(view.profile.pools.items())]
    return await render(request, "pools.html", ledger=ledger, rows=rows + [("", "", "")], profile_version=view.version)


@protected.post("/ledgers/{ledger}/pools")
async def save_pools(request: Request, ledger: str, form: dict = Depends(checked_form)):
    _, _, profiles = _services(request)
    path = f"/ui/ledgers/{ledger}/pools"
    view = await profiles.get(ledger)
    try:
        pools = {}
        for index in range(len(view.profile.pools) + 1):
            name = form.get(f"name{index}", "").strip()
            if not name:
                continue
            number = Decimal(form.get(f"limit{index}", "").strip() or "0")
            pools[name] = Pool(limit=Amount(number=number, currency=form.get(f"currency{index}", "").strip().upper()))
        await profiles.put(ledger, view.profile.model_copy(update={"pools": pools}), USER, form.get("profile_version") or None)
    except (ValidationError, LedgerStoreError, InvalidOperation) as exc:
        return back(path, _problem(exc), "error")
    return back(path, gettext_("Pools saved."))


router.include_router(protected)


def install(app: FastAPI, token: str | None) -> None:
    app.state.ui_auth = UiAuth(token)
    app.add_middleware(i18n.LanguageMiddleware)
    app.mount("/ui/static", StaticFiles(directory=Path(__file__).parent / "static"), name="ui-static")

    @app.exception_handler(LoginRequired)
    async def login_redirect(_: Request, exc: LoginRequired) -> Response:
        return RedirectResponse(f"/ui/login?{urlencode({'next': exc.next_path})}", status_code=303)

    app.include_router(router)
