"""MCP gateway: persistent stdio sessions with timeout + in-process fallback."""
from __future__ import annotations

import asyncio
import json
import sys
from contextlib import AsyncExitStack

from ..config import ROOT
from . import impl

SERVERS = {
    "clinical_terminology": "src.mcp_servers.clinical_terminology",
    "graph": "src.mcp_servers.graph_server",
    "telemetry": "src.mcp_servers.telemetry_server",
}
DIRECT = {
    ("clinical_terminology", "lookup_term"): impl.lookup_term,
    ("graph", "traverse_subgraph"): impl.traverse_subgraph,
    ("telemetry", "recent_traces"): impl.recent_traces,
    ("telemetry", "incidents"): impl.incidents,
}


class McpGateway:
    def __init__(self, enabled: bool = False, timeout: float = 5.0):
        self.enabled, self.timeout = enabled, timeout
        self._stack = AsyncExitStack()
        self._sessions: dict = {}

    async def start(self) -> None:
        if not self.enabled:
            return
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        for name, module in SERVERS.items():
            try:
                params = StdioServerParameters(command=sys.executable, args=["-W", "ignore", "-m", module], cwd=str(ROOT))
                read, write = await self._stack.enter_async_context(stdio_client(params))
                sess = await self._stack.enter_async_context(ClientSession(read, write))
                await sess.initialize()
                self._sessions[name] = sess
            except Exception:
                self._sessions.pop(name, None)

    async def stop(self) -> None:
        await self._stack.aclose()

    async def call(self, server: str, tool: str, **args) -> tuple[object, bool, bool]:
        """Returns (result, used_mcp, timed_out)."""
        sess = self._sessions.get(server)
        if sess is not None:
            try:
                res = await asyncio.wait_for(sess.call_tool(tool, args), self.timeout)
                return json.loads(res.content[0].text), True, False
            except asyncio.TimeoutError:
                return await asyncio.to_thread(DIRECT[(server, tool)], **args), False, True
            except Exception:
                pass
        return await asyncio.to_thread(DIRECT[(server, tool)], **args), False, False


gateway = McpGateway()
