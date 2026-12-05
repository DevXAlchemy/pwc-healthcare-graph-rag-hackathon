"""mcp-telemetry-store: incident and metric querying."""
from mcp.server.fastmcp import FastMCP

from . import impl

mcp = FastMCP("mcp-telemetry-store")


@mcp.tool()
def recent_traces(limit: int = 20) -> str:
    """Most recent per-query traces."""
    return impl.dumps(impl.recent_traces(limit))


@mcp.tool()
def incidents(limit: int = 20) -> str:
    """Most recent SRE alerts."""
    return impl.dumps(impl.incidents(limit))


if __name__ == "__main__":
    mcp.run()
