# Copyright (C) 2026 Intel Corporation
# SPDX-License-Identifier: Apache-2.0

import json
import os
import re
from typing import Any

import httpx2
from mcp import Client, MCPError
from mcp.client.streamable_http import streamable_http_client

MAX_MCP_RESULT_CHARS = 100_000
MAX_MCP_RESULTS = 20


class WebMCPError(RuntimeError):
    pass


def is_web_mcp_configured() -> bool:
    return bool(os.getenv("WEB_MCP_SERVER_URL", "").strip())


def _result_urls(value: Any) -> list[str]:
    if isinstance(value, str):
        value = value[:MAX_MCP_RESULT_CHARS]
        try:
            return _result_urls(json.loads(value))
        except json.JSONDecodeError:
            return re.findall(r"https://[^\s<>\"']+", value)[:MAX_MCP_RESULTS]

    if isinstance(value, dict):
        for key in ("results", "items", "webPages", "organic_results"):
            if isinstance(value.get(key), list):
                return _result_urls(value[key])
        url = value.get("url") or value.get("link")
        return [url] if isinstance(url, str) else []

    if isinstance(value, list):
        urls: list[str] = []
        for item in value[:MAX_MCP_RESULTS]:
            urls.extend(_result_urls(item))
            if len(urls) >= MAX_MCP_RESULTS:
                break
        return urls[:MAX_MCP_RESULTS]

    return []


def _tool_query_schema(tool: Any) -> dict[str, Any]:
    annotations = getattr(tool, "annotations", None)
    if isinstance(annotations, dict):
        read_only_hint = annotations.get(
            "readOnlyHint", annotations.get("read_only_hint")
        )
    else:
        read_only_hint = getattr(
            annotations,
            "read_only_hint",
            getattr(annotations, "readOnlyHint", None),
        )
    if read_only_hint is not True:
        raise WebMCPError(
            "The configured MCP search tool must declare readOnlyHint=true."
        )

    schema = getattr(tool, "inputSchema", None)
    if schema is None:
        schema = getattr(tool, "input_schema", None)
    if not isinstance(schema, dict):
        raise WebMCPError(
            "The configured MCP search tool must accept a string 'query' argument."
        )
    properties = schema.get("properties", {})
    query_schema = properties.get("query") if isinstance(properties, dict) else None
    if not isinstance(query_schema, dict) or query_schema.get("type") != "string":
        raise WebMCPError(
            "The configured MCP search tool must accept a string 'query' argument."
        )
    return schema


async def search_mcp_links(query: str) -> list[str]:
    server_url = os.getenv("WEB_MCP_SERVER_URL", "").strip()
    if not server_url:
        raise WebMCPError("The MCP web server is not configured.")

    tool_name = os.getenv("WEB_MCP_SEARCH_TOOL", "search").strip()
    if not tool_name:
        raise WebMCPError("The MCP search tool name is not configured.")

    headers = {}
    auth_token = os.getenv("WEB_MCP_AUTH_TOKEN", "").strip()
    if auth_token:
        headers["Authorization"] = f"Bearer {auth_token}"

    try:
        async with httpx2.AsyncClient(
            headers=headers,
            timeout=httpx2.Timeout(30.0, read=45.0),
        ) as http_client:
            async with streamable_http_client(
                server_url,
                http_client=http_client,
                max_sse_event_size=MAX_MCP_RESULT_CHARS,
            ) as transport:
                async with Client(transport) as client:
                    available_tools = await client.list_tools()
                    selected_tool = next(
                        (tool for tool in available_tools.tools if tool.name == tool_name),
                        None,
                    )
                    if selected_tool is None:
                        raise WebMCPError(
                            f"The configured MCP server does not expose search tool {tool_name!r}."
                        )
                    _tool_query_schema(selected_tool)
                    result = await client.call_tool(tool_name, {"query": query})
    except WebMCPError:
        raise
    except (httpx2.HTTPError, MCPError, TimeoutError, ValueError) as error:
        raise WebMCPError("The configured MCP web search failed.") from error

    if getattr(result, "isError", False) or getattr(result, "is_error", False):
        raise WebMCPError("The configured MCP web search returned an error.")

    structured = getattr(result, "structured_content", None)
    urls = _result_urls(structured) if structured is not None else []
    if not urls:
        urls = [
            url
            for block in getattr(result, "content", [])
            if isinstance(getattr(block, "text", None), str)
            for url in _result_urls(block.text)
        ]
    if not urls:
        raise WebMCPError("The configured MCP search tool returned no page URLs.")
    return urls[:MAX_MCP_RESULTS]
