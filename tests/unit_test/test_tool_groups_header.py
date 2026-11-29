from beancount_mcp.mcp_server.server import TOOL_GROUPS, requested_tools


def test_no_header_an_empty_one_or_all_offer_everything():
    assert requested_tools(None) is None
    assert requested_tools("") is None
    assert requested_tools(" , ") is None
    assert requested_tools("all") is None
    assert requested_tools("Planning, ALL") is None


def test_named_groups_are_offered_with_core_which_is_always_there():
    tools = requested_tools("planning")
    assert tools == TOOL_GROUPS["core"] | TOOL_GROUPS["planning"]
    assert "request_approval" in tools and "get_forecast" in tools and "propose_import" not in tools


def test_core_alone_and_unknown_names():
    assert requested_tools("core") == TOOL_GROUPS["core"]
    assert requested_tools("nonsense") == TOOL_GROUPS["core"], "a typo narrows to the core group, never widens"
    assert requested_tools("planning, nonsense") == TOOL_GROUPS["core"] | TOOL_GROUPS["planning"]
