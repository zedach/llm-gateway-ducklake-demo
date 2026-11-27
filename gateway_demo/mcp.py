"""A minimal MCP client (JSON-RPC over streamable HTTP) for QoD's /mcp endpoint.

The scripted agent and the tests use it with the agent's personal access token; QoD accepts a
PAT here and on REST, never on Flight SQL.
"""
import itertools
import json
import time

import httpx

from gateway_demo import config


class MCPError(RuntimeError):
    pass


class MCPClient:
    def __init__(self, pat: str, base_url: str | None = None, timeout: float = 600):
        self.http = httpx.Client(
            base_url=base_url or config.manager_url(), timeout=timeout,
            headers={"Authorization": f"Bearer {pat}", "Accept": "application/json, text/event-stream"})
        self._ids = itertools.count(1)
        self._session = None
        self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                "clientInfo": {"name": "scripted-agent", "version": "1.0"}})
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _send(self, body: dict):
        headers = {"Mcp-Session-Id": self._session} if self._session else {}
        r = self.http.post("/mcp", json=body, headers=headers)
        self._session = r.headers.get("mcp-session-id", self._session)
        if r.status_code == 202 or not r.content:
            return None
        text = r.text
        if r.headers.get("content-type", "").startswith("text/event-stream"):
            data = [line[5:].strip() for line in text.splitlines() if line.startswith("data:")]
            text = data[-1] if data else ""
        if not text.startswith("{"):
            raise MCPError(f"{r.status_code} {text[:300]}")
        return json.loads(text)

    def rpc(self, method: str, params: dict | None = None) -> dict:
        reply = self._send({"jsonrpc": "2.0", "id": next(self._ids), "method": method, "params": params or {}})
        if reply is None:
            raise MCPError(f"no reply to {method}")
        return reply

    def call(self, tool: str, **arguments) -> tuple[bool, str]:
        """Call a tool; returns (ok, text)."""
        reply = self.rpc("tools/call", {"name": tool, "arguments": arguments})
        if "error" in reply:
            return False, json.dumps(reply["error"])
        result = reply["result"]
        text = "\n".join(part.get("text", "") for part in result.get("content", []))
        return not result.get("isError", False), text

    def call_retry(self, tool: str, timeout: float = 180, **arguments) -> tuple[bool, str]:
        """call(), retried while the target pool is still starting (a new branch's pool)."""
        deadline = time.time() + timeout
        while True:
            ok, text = self.call(tool, **arguments)
            transient = any(t in text for t in ("Unavailable", "resuming", "starting", "no node", "ConnectException", "not ready", "retry in a few seconds",
                                                 "cannot connect to the Quack node"))
            if ok or not transient or time.time() > deadline:
                return ok, text
            time.sleep(3)
