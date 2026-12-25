"""Paseo agents as a conversation agent."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Any, Literal

from homeassistant.components import conversation, persistent_notification
from homeassistant.const import MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import intent
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PaseoConfigEntry
from .api import PaseoError
from .const import (
    BACKGROUND_TIMEOUT,
    CONF_BACKGROUND,
    CONF_MODE,
    CONF_PROMPT,
    CONF_PROVIDER,
    CONF_TIMEOUT,
    CONF_WORKSPACE,
    DEFAULT_BACKGROUND,
    DEFAULT_MODE,
    DEFAULT_PROMPT,
    DEFAULT_PROVIDER,
    DEFAULT_TIMEOUT,
    DOMAIN,
    EVENT_FINISHED,
    POLL_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

MESSAGES = {
    "en": {
        "unreachable": "I can't reach Paseo right now.",
        "still_working": "I'm still working on it, and I'll let you know when it's done.",
        "permission": "The agent is waiting for permission in Paseo.",
        "empty": "The agent finished without an answer.",
        "failed": "The agent stopped with an error.",
    },
    "nl": {
        "unreachable": "Ik kan Paseo nu niet bereiken.",
        "still_working": "Ik ben er nog mee bezig, en ik laat het weten als het klaar is.",
        "permission": "De agent wacht in Paseo op toestemming.",
        "empty": "De agent is klaar, maar gaf geen antwoord.",
        "failed": "De agent is gestopt met een fout.",
    },
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PaseoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the conversation entity."""
    async_add_entities([PaseoConversationEntity(entry)])


class PaseoConversationEntity(conversation.ConversationEntity):
    """Passes each conversation on to its own Paseo agent."""

    _attr_has_entity_name = True
    _attr_name = None

    def __init__(self, entry: PaseoConfigEntry) -> None:
        """Set up the entity."""
        self.entry = entry
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Paseo",
            model="Agents",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def supported_languages(self) -> list[str] | Literal["*"]:
        """Agents understand any language."""
        return MATCH_ALL

    def _option(self, key: str, default: Any) -> Any:
        return self.entry.options.get(key, self.entry.data.get(key, default))

    async def _async_handle_message(
        self,
        user_input: conversation.ConversationInput,
        chat_log: conversation.ChatLog,
    ) -> conversation.ConversationResult:
        """Send the request to the conversation's agent and wait for its answer."""
        data = self.entry.runtime_data
        messages = MESSAGES["nl" if user_input.language.startswith("nl") else "en"]
        prompt = _one_line(f"[{self._origin(user_input)}] {user_input.text}")
        conversation_id = chat_log.conversation_id

        try:
            agent_id = data.sessions.get(conversation_id)
            if agent_id is not None:
                try:
                    await data.client.send_prompt(agent_id, prompt)
                except PaseoError as err:
                    _LOGGER.info("Agent %s is gone (%s), starting a new one", agent_id, err)
                    agent_id = None
            if agent_id is None:
                agent_id = await self._async_create_agent(user_input.text, prompt)
            data.sessions.set(conversation_id, agent_id)
            reply = await self._async_wait(agent_id, float(self._option(CONF_TIMEOUT, DEFAULT_TIMEOUT)), messages)
        except PaseoError as err:
            _LOGGER.warning("Paseo failed: %s", err)
            response = intent.IntentResponse(language=user_input.language)
            response.async_set_error(intent.IntentResponseErrorCode.UNKNOWN, messages["unreachable"])
            return conversation.ConversationResult(response=response, conversation_id=conversation_id)

        if reply is None:
            reply = messages["still_working"]
            self.entry.async_create_background_task(
                self.hass,
                self._async_finish_later(agent_id, user_input, conversation_id, messages),
                f"{DOMAIN} {agent_id}",
            )

        chat_log.async_add_assistant_content_without_tools(
            conversation.AssistantContent(agent_id=user_input.agent_id, content=_speakable(reply))
        )
        return conversation.async_get_result_from_chat_log(user_input, chat_log)

    async def _async_create_agent(self, text: str, prompt: str) -> str:
        arguments: dict[str, Any] = {
            "title": _one_line(text)[:60] or "Home Assistant",
            "provider": self._option(CONF_PROVIDER, DEFAULT_PROVIDER),
            "initialPrompt": prompt,
            "background": bool(self._option(CONF_BACKGROUND, DEFAULT_BACKGROUND)),
            "labels": {"source": "home-assistant"},
            "settings": {
                "modeId": self._option(CONF_MODE, DEFAULT_MODE),
                "systemPrompt": self._option(CONF_PROMPT, DEFAULT_PROMPT),
            },
        }
        if workspace := self._option(CONF_WORKSPACE, None):
            arguments["workspaceId"] = workspace
        return await self.entry.runtime_data.client.create_agent(**arguments)

    async def _async_wait(self, agent_id: str, timeout: float, messages: dict[str, str]) -> str | None:
        """Return the agent's answer once its turn ends, or None after the timeout."""
        client = self.entry.runtime_data.client
        deadline = time.monotonic() + timeout
        while True:
            await asyncio.sleep(POLL_INTERVAL)
            status = await client.status(agent_id)
            snapshot = status.get("snapshot") or {}
            if snapshot.get("pendingPermissions"):
                return messages["permission"]
            if status.get("status") != "running" and not snapshot.get("activeTurn"):
                if status.get("status") == "error":
                    return messages["failed"]
                return await client.last_reply(agent_id) or messages["empty"]
            if time.monotonic() > deadline:
                return None

    async def _async_finish_later(
        self,
        agent_id: str,
        user_input: conversation.ConversationInput,
        conversation_id: str,
        messages: dict[str, str],
    ) -> None:
        """Tell Home Assistant when an agent that took too long is done."""
        try:
            reply = await self._async_wait(agent_id, BACKGROUND_TIMEOUT, messages)
        except PaseoError as err:
            _LOGGER.warning("Lost track of agent %s: %s", agent_id, err)
            return
        if reply is None:
            return
        self.hass.bus.async_fire(
            EVENT_FINISHED,
            {
                "agent_id": agent_id,
                "conversation_id": conversation_id,
                "device_id": user_input.device_id,
                "satellite_id": user_input.satellite_id,
                "request": user_input.text,
                "response": _speakable(reply),
            },
        )
        persistent_notification.async_create(
            self.hass, reply, title=_one_line(user_input.text)[:60], notification_id=f"{DOMAIN}_{agent_id}"
        )

    def _origin(self, user_input: conversation.ConversationInput) -> str:
        """Name the satellite and its area, such as 'Kitchen satellite · Kitchen'."""
        device_id = user_input.device_id
        if device_id is None and user_input.satellite_id:
            entity = er.async_get(self.hass).async_get(user_input.satellite_id)
            device_id = entity.device_id if entity else None
        device = dr.async_get(self.hass).async_get(device_id) if device_id else None
        if device is None:
            return "Home Assistant"
        name = device.name_by_user or device.name or "Home Assistant"
        area = ar.async_get(self.hass).async_get_area(device.area_id) if device.area_id else None
        return f"{name} · {area.name}" if area else name


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _speakable(text: str) -> str:
    """Drop the markdown that text-to-speech would read aloud."""
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"\*+|`+", "", text)
    text = re.sub(r"^\s*(#+|>)\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*[-•]\s+", "", text, flags=re.MULTILINE)
    return text.strip()
