"""mcp-clinical-terminology: ICD-10 / RxNorm / brand-to-generic code lookup."""
from mcp.server.fastmcp import FastMCP

from . import impl

mcp = FastMCP("mcp-clinical-terminology")


@mcp.tool()
def lookup_term(term: str, tenant_id: str = "") -> str:
    """Resolve a drug, brand, RxNorm code, ICD-10 code or policy mention to canonical node IDs."""
    return impl.dumps(impl.lookup_term(term, tenant_id))


if __name__ == "__main__":
    mcp.run()
