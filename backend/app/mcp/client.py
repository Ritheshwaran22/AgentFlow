import asyncio
import sys
import threading
from typing import Any

from fastmcp import Client, FastMCP

from app.core.config import Settings, settings
from app.core.logging import get_correlation_id, get_logger

_mcp_logger = get_logger("agentcore.mcp.client")


class MCPToolClient:
    """Persistent, thread-safe FastMCP client wrapper for synchronous LangGraph nodes.

    Maintains one background asyncio event loop and one open FastMCP Client session
    for the application lifecycle instead of creating a new server or connection per call.
    """

    def __init__(
        self,
        *,
        target: FastMCP | str,
        mcp_token: str | None = None,
        app_settings: Settings | None = None,
    ) -> None:
        cfg = app_settings or settings
        self._target = target
        self._mcp_token = mcp_token if mcp_token is not None else cfg.effective_mcp_token
        self._call_lock = threading.Lock()
        self._loop = (
            asyncio.SelectorEventLoop()
            if sys.platform == "win32"
            else asyncio.new_event_loop()
        )
        self._ready = threading.Event()
        self._stop_event: asyncio.Event | None = None
        self._init_error: BaseException | None = None
        self._client: Client | None = None
        self._closed = False
        self._thread = threading.Thread(
            target=self._run_loop, name="agentcore-mcp-client", daemon=True
        )
        self._thread.start()
        self._ready.wait(timeout=15)
        if self._init_error is not None:
            raise RuntimeError("Failed to initialize MCP client session.") from self._init_error

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._lifecycle())
        except (OSError, RuntimeError, ValueError) as exc:  # pragma: no cover - startup failure guard
            self._init_error = exc
            self._ready.set()
        finally:
            try:
                self._loop.run_until_complete(self._loop.shutdown_asyncgens())
                self._loop.run_until_complete(self._loop.shutdown_default_executor())
            except RuntimeError:
                self._client = None
            self._loop.close()

    async def _lifecycle(self) -> None:
        auth_arg = self._mcp_token if isinstance(self._target, str) else None
        self._stop_event = asyncio.Event()
        async with Client(self._target, auth=auth_arg) as client:
            self._client = client
            self._ready.set()
            await self._stop_event.wait()
        self._client = None

    def call_tool(
        self, name: str, arguments: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Invoke an MCP tool over the persistent Client session."""
        if self._closed or self._client is None or not self._loop.is_running():
            raise RuntimeError("MCP client session is not active.")

        meta: dict[str, Any] = {}
        if self._mcp_token:
            meta["mcp_token"] = self._mcp_token
        cid = get_correlation_id()
        if cid:
            meta["correlation_id"] = cid
        _mcp_logger.info(
            "mcp_tool_call_started",
            extra={"tool": name, "correlation_id": cid},
        )
        with self._call_lock:
            future = asyncio.run_coroutine_threadsafe(
                self._call_tool_async(name, arguments or {}, meta or None), self._loop
            )
            return future.result(timeout=30)

    async def _call_tool_async(
        self, name: str, arguments: dict[str, Any], meta: dict[str, Any] | None
    ) -> dict[str, Any]:
        assert self._client is not None
        result = await self._client.call_tool(name, arguments, meta=meta)
        if isinstance(result.data, dict):
            return result.data
        if result.structured_content and isinstance(result.structured_content, dict):
            return result.structured_content
        return {"result": result.data}

    def list_tools(self) -> list[str]:
        if self._closed or self._client is None or not self._loop.is_running():
            raise RuntimeError("MCP client session is not active.")
        with self._call_lock:
            future = asyncio.run_coroutine_threadsafe(
                self._client.list_tools(), self._loop
            )
            tools = future.result(timeout=15)
            return [tool.name for tool in tools]

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._loop.is_running() and self._stop_event is not None:
            self._loop.call_soon_threadsafe(self._stop_event.set)
        self._thread.join(timeout=5)
