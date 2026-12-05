"""mcp-azure-cosmos-graph: subgraph traversal over the tenant-partitioned graph store."""
from mcp.server.fastmcp import FastMCP

from . import impl

mcp = FastMCP("mcp-azure-cosmos-graph")


@mcp.tool()
def traverse_subgraph(tenant_id: str, seeds: list[str], max_hops: int = 2, top_k: int = 15) -> str:
    """1-3 hop traversal from seed entity IDs; returns pruned edges plus raw size."""
    return impl.dumps(impl.traverse_subgraph(tenant_id, seeds, max_hops, top_k))


@mcp.tool()
def get_node(tenant_id: str, node_id: str) -> str:
    """Fetch one node's properties."""
    from ..storage.factory import graph_store

    return impl.dumps(graph_store().node(tenant_id, node_id))


if __name__ == "__main__":
    mcp.run()
