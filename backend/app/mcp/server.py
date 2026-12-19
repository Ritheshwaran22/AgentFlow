from collections.abc import Callable
from datetime import datetime

from fastmcp import FastMCP
from fastmcp.server.auth import StaticTokenVerifier
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.db.session import SessionLocal
from app.mcp.tools import AgentCoreMCPToolService, register_mcp_tools
from app.policy.engine import PolicyEngine


def _build_mcp_auth_verifier(app_settings: Settings) -> StaticTokenVerifier:
    mcp_token = app_settings.effective_mcp_token
    if not mcp_token:
        tokens: dict[str, dict[str, object]] = {}
    else:
        tokens = {
            mcp_token: {
                "client_id": "agentcore-workflow",
                "scopes": ["mcp:read", "mcp:execute"],
            }
        }
    return StaticTokenVerifier(tokens=tokens, required_scopes=["mcp:read"])


def create_mcp_server(
    *,
    session_factory: Callable[[], Session] = SessionLocal,
    policy_engine: PolicyEngine | None = None,
    app_settings: Settings | None = None,
    clock: Callable[[], datetime] | None = None,
) -> FastMCP:
    """Create the authenticated AgentCore FastMCP server with registered tools."""
    cfg = app_settings or settings
    mcp = FastMCP(
        name="agentcore-mcp",
        instructions=(
            "AgentCore controlled customer-operations MCP tools. "
            "Read tools enforce customer ownership; operational tools enforce "
            "deterministic policy and signed human approval verification."
        ),
        version="0.1.0",
        auth=_build_mcp_auth_verifier(cfg),
        mask_error_details=True,
    )
    tool_service = AgentCoreMCPToolService(
        session_factory=session_factory,
        policy_engine=policy_engine,
        app_settings=cfg,
        clock=clock,
    )
    register_mcp_tools(mcp, tool_service)
    return mcp


def create_standalone_http_app():
    """ASGI app factory for running the MCP server standalone via Uvicorn."""
    server = create_mcp_server()
    return server.http_app(path="/mcp", transport="streamable-http")


if __name__ == "__main__":
    standalone_server = create_mcp_server()
    standalone_server.run(
        transport="streamable-http",
        host=settings.mcp_host,
        port=settings.mcp_port,
        path="/mcp",
    )
