import asyncio

from fastmcp import Client

from beancount_mcp.api.app import create_app
from beancount_mcp.config import Settings


def tool_names(tmp_path, **settings) -> set[str]:
    app = create_app(Settings(data_dir=tmp_path / "data", mcp_enabled=True, _env_file=None, **settings))

    async def main():
        async with Client(app.state.mcp) as client:
            return {tool.name for tool in await client.list_tools()}

    return asyncio.run(main())


def test_request_approval_is_offered_unless_the_deployment_turns_it_off(tmp_path):
    assert "request_approval" in tool_names(tmp_path)
    assert "request_approval" not in tool_names(tmp_path / "off", mcp_request_approval=False)
    assert "record_expense" in tool_names(tmp_path / "off2", mcp_request_approval=False)
