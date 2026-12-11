import asyncio
from types import SimpleNamespace

import pytest

from app import web_mcp


def test_search_result_parser_extracts_bounded_url_shapes():
    parsed = web_mcp._result_urls(
        {
            "results": [
                {"url": "https://example.com/one"},
                {"link": "https://example.org/two"},
            ]
        }
    )
    assert parsed == ["https://example.com/one", "https://example.org/two"]
    assert web_mcp._result_urls("See https://example.net/page for details") == [
        "https://example.net/page"
    ]


def test_search_tool_must_accept_query_as_string():
    tool = SimpleNamespace(
        inputSchema={"properties": {"query": {"type": "string"}}},
        annotations=SimpleNamespace(read_only_hint=True),
    )
    assert web_mcp._tool_query_schema(tool) == tool.inputSchema

    invalid = SimpleNamespace(
        inputSchema={"properties": {"query": {"type": "object"}}},
        annotations=SimpleNamespace(read_only_hint=True),
    )
    with pytest.raises(web_mcp.WebMCPError, match="string 'query'"):
        web_mcp._tool_query_schema(invalid)

    writable = SimpleNamespace(
        inputSchema={"properties": {"query": {"type": "string"}}},
        annotations=SimpleNamespace(read_only_hint=False),
    )
    with pytest.raises(web_mcp.WebMCPError, match="readOnlyHint=true"):
        web_mcp._tool_query_schema(writable)


def test_search_mcp_uses_only_configured_tool_and_query(monkeypatch):
    calls = []

    class AsyncContext:
        def __init__(self, value):
            self.value = value

        async def __aenter__(self):
            return self.value

        async def __aexit__(self, *_args):
            pass

    class HTTPClient:
        def __init__(self, **kwargs):
            calls.append(("http", kwargs))

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            pass

    class MCPClient:
        def __init__(self, transport):
            assert transport == "transport-streams"

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            pass

        async def list_tools(self):
            return SimpleNamespace(
                tools=[
                    SimpleNamespace(
                        name="search",
                        inputSchema={"properties": {"query": {"type": "string"}}},
                        annotations=SimpleNamespace(read_only_hint=True),
                    ),
                    SimpleNamespace(
                        name="write",
                        inputSchema={"properties": {}},
                        annotations=SimpleNamespace(read_only_hint=False),
                    ),
                ]
            )

        async def call_tool(self, name, arguments):
            calls.append((name, arguments))
            return SimpleNamespace(
                structured_content={"results": [{"url": "https://example.com/result"}]},
                content=[],
            )

    monkeypatch.setenv("WEB_MCP_SERVER_URL", "https://search.example/mcp")
    monkeypatch.setenv("WEB_MCP_SEARCH_TOOL", "search")
    monkeypatch.setenv("WEB_MCP_AUTH_TOKEN", "test-token")
    monkeypatch.setattr(web_mcp.httpx2, "AsyncClient", HTTPClient)
    monkeypatch.setattr(
        web_mcp,
        "streamable_http_client",
        lambda *_args, **_kwargs: AsyncContext("transport-streams"),
    )
    monkeypatch.setattr(web_mcp, "Client", MCPClient)

    urls = asyncio.run(web_mcp.search_mcp_links("research query"))

    assert urls == ["https://example.com/result"]
    assert calls[-1] == ("search", {"query": "research query"})
