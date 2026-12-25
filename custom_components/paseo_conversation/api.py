"""A small client for Paseo's MCP server."""

from __future__ import annotations

import itertools
import json
from typing import Any

import aiohttp


class PaseoError(Exception):
    """Paseo could not be reached or answered with an error."""


class PaseoAuthError(PaseoError):
    """Paseo rejected the token."""


class PaseoClient:
    """Calls the tools of Paseo's MCP server (https://paseo.sh/docs/mcp)."""

    def __init__(self, session: aiohttp.ClientSession, url: str, token: str) -> None:
        """Set up the client."""
        self._session = session
        self._url = url
        self._token = token
        self._ids = itertools.count(1)

    async def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Call a tool and return its JSON result."""
        request_id = next(self._ids)
        try:
            async with self._session.post(
                self._url,
                json={
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "method": "tools/call",
                    "params": {"name": name, "arguments": arguments},
                },
                headers={
                    "Authorization": f"Bearer {self._token}",
                    "Accept": "application/json, text/event-stream",
                },
                timeout=aiohttp.ClientTimeout(total=30),
            ) as response:
                if response.status in (401, 403):
                    raise PaseoAuthError(f"HTTP {response.status}")
                body = await response.text()
                if response.status != 200:
                    raise PaseoError(f"HTTP {response.status}: {body[:200]}")
        except (aiohttp.ClientError, TimeoutError) as err:
            raise PaseoError(str(err) or type(err).__name__) from err

        message = _jsonrpc_message(body, request_id)
        if "error" in message:
            raise PaseoError(message["error"].get("message", str(message["error"])))
        result = message.get("result", {})
        text = "\n".join(part.get("text", "") for part in result.get("content", []) if part.get("type") == "text")
        if result.get("isError"):
            raise PaseoError(text or f"{name} failed")
        return _tool_json(text)

    async def list_workspaces(self) -> list[dict[str, Any]]:
        """Return the active workspaces."""
        return (await self.call("list_workspaces", {"limit": 100})).get("workspaces", [])

    async def create_agent(self, **arguments: Any) -> str:
        """Create an agent that starts on its first prompt; return its ID."""
        return (await self.call("create_agent", arguments))["agentId"]

    async def send_prompt(self, agent_id: str, prompt: str) -> None:
        """Send a prompt to an agent, interrupting a running turn."""
        await self.call("send_agent_prompt", {"agentId": agent_id, "prompt": prompt})

    async def status(self, agent_id: str) -> dict[str, Any]:
        """Return the agent's status and snapshot."""
        return await self.call("get_agent_status", {"agentId": agent_id})

    async def last_reply(self, agent_id: str) -> str:
        """Return what the agent wrote after the last prompt."""
        activity = await self.call("get_agent_activity", {"agentId": agent_id, "limit": 200})
        return parse_last_reply(activity.get("content", ""))


def _jsonrpc_message(body: str, request_id: int) -> dict[str, Any]:
    """Return the JSON-RPC answer from a JSON or server-sent events body."""
    body = body.strip()
    if body.startswith("{"):
        return json.loads(body)
    for line in body.splitlines():
        if line.startswith("data:"):
            message = json.loads(line[5:].strip())
            if message.get("id") == request_id:
                return message
    raise PaseoError("No answer in the response")


def _tool_json(text: str) -> dict[str, Any]:
    """Return the JSON in a tool result, which may start with a summary line."""
    start = text.find("{")
    if start < 0:
        raise PaseoError(text[:200] or "Empty tool result")
    return json.loads(text[start:])


def parse_last_reply(content: str) -> str:
    """Return the agent's text after the last [User] entry of an activity summary.

    Entries start with a tag in square brackets, such as [User] or [Shell];
    the agent's own text has no tag.
    """
    lines = content.splitlines()
    last_user = max((i for i, line in enumerate(lines) if line.startswith("[User] ")), default=-1)
    reply = [line for line in lines[last_user + 1 :] if not _is_tagged(line)]
    return "\n".join(reply).strip()


def _is_tagged(line: str) -> bool:
    if not line.startswith("["):
        return False
    end = line.find("] ")
    tag = line[1:end] if end > 0 else ""
    return bool(tag) and tag[0].isupper() and all(c.isalnum() or c in " _-" for c in tag)
