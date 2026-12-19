from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.tools.campus_mcp_backend import TOOL_HANDLERS
from app.tools.mcp_models import MCPToolResult


class MCPGateway:
    def __init__(self) -> None:
        self.settings = get_settings()
        repo_root = Path(__file__).resolve().parents[2]
        self.server_script = repo_root / self.settings.campus_mcp_server_script

    def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if not self.settings.enable_campus_mcp_tools:
            return MCPToolResult(
                status="error",
                tool_name=tool_name,
                result_type="error",
                message="campus MCP tools are disabled",
            ).as_dict()
        try:
            return asyncio.run(self._call_tool_async(tool_name, arguments))
        except ModuleNotFoundError as exc:
            if exc.name == "mcp":
                return self._call_tool_local(tool_name, arguments)
            return MCPToolResult(
                status="error",
                tool_name=tool_name,
                result_type="error",
                message=f"MCP tool call failed: {exc}",
            ).as_dict()
        except Exception as exc:
            return MCPToolResult(
                status="error",
                tool_name=tool_name,
                result_type="error",
                message=f"MCP tool call failed: {exc}",
            ).as_dict()

    async def _call_tool_async(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        from mcp import ClientSession, StdioServerParameters, types
        from mcp.client.stdio import stdio_client

        params = StdioServerParameters(
            command=sys.executable,
            args=[str(self.server_script)],
            env=os.environ.copy(),
        )
        async with stdio_client(params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.call_tool(tool_name, arguments=arguments)
        return self._normalize_result(tool_name, result)

    def _call_tool_local(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        handler = TOOL_HANDLERS.get(tool_name)
        if handler is None:
            return MCPToolResult(
                status="error",
                tool_name=tool_name,
                result_type="error",
                message=f"MCP tool call failed: unknown local fallback tool '{tool_name}'",
            ).as_dict()
        try:
            payload = handler(**arguments)
        except Exception as exc:
            return MCPToolResult(
                status="error",
                tool_name=tool_name,
                result_type="error",
                message=f"MCP local fallback failed: {exc}",
            ).as_dict()
        if not isinstance(payload, dict):
            payload = {"message": str(payload)}
        return MCPToolResult(
            status=payload.get("status", "success"),
            tool_name=tool_name,
            result_type=payload.get("result_type", "text"),
            title=payload.get("title", ""),
            summary=payload.get("summary", ""),
            payload=payload.get("payload", {}),
            items=payload.get("items", []),
            url=payload.get("url"),
            source_url=payload.get("source_url"),
            next_step=payload.get("next_step"),
            message=payload.get("message", ""),
        ).as_dict()

    def _normalize_result(self, tool_name: str, result: Any) -> dict[str, Any]:
        structured = getattr(result, "structuredContent", None)
        if isinstance(structured, dict):
            payload = structured
        else:
            payload = self._extract_text_payload(getattr(result, "content", []))

        if not isinstance(payload, dict):
            payload = {"message": str(payload)}

        return MCPToolResult(
            status="error" if getattr(result, "isError", False) else payload.get("status", "success"),
            tool_name=tool_name,
            result_type=payload.get("result_type", "text"),
            title=payload.get("title", ""),
            summary=payload.get("summary", ""),
            payload=payload.get("payload", {}),
            items=payload.get("items", []),
            url=payload.get("url"),
            source_url=payload.get("source_url"),
            next_step=payload.get("next_step"),
            message=payload.get("message", ""),
        ).as_dict()

    def _extract_text_payload(self, content: list[Any]) -> dict[str, Any] | str:
        for item in content:
            text = getattr(item, "text", None)
            if not isinstance(text, str):
                continue
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return text
        return {}
