"""Which Paseo agent belongs to which conversation."""

from __future__ import annotations

import time

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN, SESSION_TTL


class Sessions:
    """Conversation IDs and their Paseo agents, kept across restarts."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        """Set up the store."""
        self._store: Store[dict[str, dict[str, float | str]]] = Store(hass, 1, f"{DOMAIN}.{entry_id}")
        self._agents: dict[str, dict[str, float | str]] = {}

    async def async_load(self) -> None:
        """Load the stored conversations."""
        self._agents = await self._store.async_load() or {}
        self._prune()

    async def async_remove(self) -> None:
        """Delete the stored conversations."""
        await self._store.async_remove()

    def get(self, conversation_id: str) -> str | None:
        """Return the agent of a conversation."""
        session = self._agents.get(conversation_id)
        return str(session["agent_id"]) if session else None

    def set(self, conversation_id: str, agent_id: str) -> None:
        """Remember the agent of a conversation."""
        self._agents[conversation_id] = {"agent_id": agent_id, "used": time.time()}
        self._prune()
        self._store.async_delay_save(lambda: self._agents, 10)

    def _prune(self) -> None:
        cutoff = time.time() - SESSION_TTL
        for conversation_id in [c for c, s in self._agents.items() if float(s["used"]) < cutoff]:
            del self._agents[conversation_id]
