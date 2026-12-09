"""Which MCP tools belong together, and how a deployment or a connection narrows that set.

It lives on its own so both transports can name the same groups without importing each other: the HTTP agent router
reports the groups in `/capabilities`, and the MCP server registers them.
"""

TOOL_GROUPS: dict[str, frozenset[str]] = {
    "core": frozenset({
        "list_ledgers", "create_ledger", "list_account_types", "list_accounts", "get_balances", "search_transactions", "get_transaction",
        "record_expense", "record_income", "record_transfer", "reconcile_account", "open_account", "close_account", "amend_transaction",
        "delete_transaction", "list_recipes", "perform_recipe", "get_open_items", "get_due", "get_credit_pools", "get_financial_position",
        "list_my_proposals", "get_proposal", "request_approval", "get_preferences", "withdraw_proposal", "propose_transaction",
    }),
    "planning": frozenset({"get_budgets", "suggest_budgets", "get_goals", "get_recurring", "suggest_recurring", "record_recurring", "get_income_statement", "get_checks", "get_breakdown", "calculate", "get_tax_summary", "get_forecast", "get_patterns", "get_debt_plan", "get_holdings"}),
    "statements": frozenset({"list_imports", "get_import", "propose_import", "submit_statement", "propose_reconciliation"}),
    "receipts": frozenset({"get_receipt"}),
    "setup": frozenset({"get_setup", "preview_recipe", "propose_setup"}),
}

TOOL_GROUPS_HEADER = "x-tool-groups"


def enabled_groups(setting: str) -> frozenset[str]:
    """The groups a deployment asked for: `all`, or names separated by commas."""
    wanted = {part.strip() for part in setting.split(",") if part.strip()}
    if not wanted or "all" in wanted:
        return frozenset(TOOL_GROUPS)
    unknown = wanted - set(TOOL_GROUPS)
    if unknown:
        raise ValueError(f"unknown tool group(s) {', '.join(sorted(unknown))}; the groups are {', '.join(TOOL_GROUPS)}")
    return frozenset(wanted)


def requested_tools(header: str | None) -> frozenset[str] | None:
    """The tools one connection asked for with `X-Tool-Groups`: the core group always, plus the groups named. No header, an empty one
    or `all` means everything the deployment registered. A name nobody knows is ignored, so a typo hides nothing more than it says."""
    if header is None:
        return None
    wanted = {part.strip().lower() for part in header.split(",") if part.strip()}
    if not wanted or "all" in wanted:
        return None
    return frozenset(name for group in {"core", *wanted} if group in TOOL_GROUPS for name in TOOL_GROUPS[group])
