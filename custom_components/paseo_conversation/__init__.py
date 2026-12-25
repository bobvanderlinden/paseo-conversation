"""Paseo agents as conversation agents in Home Assistant."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import PaseoAuthError, PaseoClient, PaseoError
from .const import CONF_TOKEN, CONF_URL
from .sessions import Sessions

PLATFORMS = [Platform.CONVERSATION]


@dataclass
class PaseoData:
    """What the conversation entity needs."""

    client: PaseoClient
    sessions: Sessions


type PaseoConfigEntry = ConfigEntry[PaseoData]


async def async_setup_entry(hass: HomeAssistant, entry: PaseoConfigEntry) -> bool:
    """Set up Paseo Conversation from a config entry."""
    client = PaseoClient(async_get_clientsession(hass), entry.data[CONF_URL], entry.data[CONF_TOKEN])
    try:
        await client.list_workspaces()
    except PaseoAuthError as err:
        raise ConfigEntryAuthFailed("Paseo rejected the token") from err
    except PaseoError as err:
        raise ConfigEntryNotReady(f"Paseo is not reachable: {err}") from err

    sessions = Sessions(hass, entry.entry_id)
    await sessions.async_load()
    entry.runtime_data = PaseoData(client, sessions)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PaseoConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: PaseoConfigEntry) -> None:
    """Forget the conversations of a removed entry."""
    await Sessions(hass, entry.entry_id).async_remove()


async def _async_reload(hass: HomeAssistant, entry: PaseoConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
