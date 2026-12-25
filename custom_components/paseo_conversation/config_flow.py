"""Config flow for Paseo Conversation."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import PaseoAuthError, PaseoClient, PaseoError
from .const import (
    CONF_BACKGROUND,
    CONF_MODE,
    CONF_PROMPT,
    CONF_PROVIDER,
    CONF_TIMEOUT,
    CONF_TOKEN,
    CONF_URL,
    CONF_WORKSPACE,
    DEFAULT_BACKGROUND,
    DEFAULT_MODE,
    DEFAULT_PROMPT,
    DEFAULT_PROVIDER,
    DEFAULT_TIMEOUT,
    DOMAIN,
)

CONNECTION_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_URL): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
        vol.Required(CONF_TOKEN): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
    }
)


async def _async_workspaces(hass, url: str, token: str) -> list[dict[str, Any]]:
    return await PaseoClient(async_get_clientsession(hass), url, token).list_workspaces()


def _agent_schema(workspaces: list[dict[str, Any]], current: Mapping[str, Any]) -> vol.Schema:
    options = [
        SelectOptionDict(value=w["workspaceId"], label=f"{w.get('name') or w['workspaceId']} ({w.get('cwd', '')})")
        for w in workspaces
    ]
    workspace = vol.Optional(CONF_WORKSPACE)
    if current.get(CONF_WORKSPACE):
        workspace = vol.Optional(CONF_WORKSPACE, description={"suggested_value": current[CONF_WORKSPACE]})
    return vol.Schema(
        {
            workspace: SelectSelector(SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)),
            vol.Required(CONF_PROVIDER, default=current.get(CONF_PROVIDER, DEFAULT_PROVIDER)): str,
            vol.Required(CONF_MODE, default=current.get(CONF_MODE, DEFAULT_MODE)): str,
            vol.Required(CONF_PROMPT, default=current.get(CONF_PROMPT, DEFAULT_PROMPT)): TextSelector(
                TextSelectorConfig(multiline=True)
            ),
            vol.Required(CONF_TIMEOUT, default=current.get(CONF_TIMEOUT, DEFAULT_TIMEOUT)): NumberSelector(
                NumberSelectorConfig(min=5, max=600, step=5, unit_of_measurement="s", mode=NumberSelectorMode.BOX)
            ),
            vol.Required(CONF_BACKGROUND, default=current.get(CONF_BACKGROUND, DEFAULT_BACKGROUND)): BooleanSelector(),
        }
    )


class PaseoConfigFlow(ConfigFlow, domain=DOMAIN):
    """Connect to a Paseo daemon's MCP server."""

    VERSION = 1

    def __init__(self) -> None:
        """Set up the flow."""
        self._connection: dict[str, Any] = {}
        self._workspaces: list[dict[str, Any]] = []

    async def _async_check(self, user_input: dict[str, Any], errors: dict[str, str]) -> bool:
        try:
            self._workspaces = await _async_workspaces(self.hass, user_input[CONF_URL], user_input[CONF_TOKEN])
        except PaseoAuthError:
            errors["base"] = "invalid_auth"
        except PaseoError:
            errors["base"] = "cannot_connect"
        return not errors

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the MCP server's URL and a token."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._async_abort_entries_match({CONF_URL: user_input[CONF_URL]})
            if await self._async_check(user_input, errors):
                self._connection = user_input
                return await self.async_step_agent()
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(CONNECTION_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_agent(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask where and how the agents run."""
        if user_input is not None:
            return self.async_create_entry(title="Paseo", data=self._connection, options=user_input)
        return self.async_show_form(step_id="agent", data_schema=_agent_schema(self._workspaces, {}))

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Ask for a new token."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Check and save the new token."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**entry.data, CONF_TOKEN: user_input[CONF_TOKEN]}
            if await self._async_check(data, errors):
                return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {vol.Required(CONF_TOKEN): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))}
            ),
            errors=errors,
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Change the URL or the token."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None and await self._async_check(user_input, errors):
            return self.async_update_reload_and_abort(entry, data=user_input)
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                CONNECTION_SCHEMA, user_input or {CONF_URL: entry.data[CONF_URL]}
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Change where and how the agents run."""
        return PaseoOptionsFlow()


class PaseoOptionsFlow(OptionsFlow):
    """Change the agent settings."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the agent settings."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        try:
            workspaces = await self.config_entry.runtime_data.client.list_workspaces()
        except PaseoError:
            workspaces = []
        return self.async_show_form(step_id="init", data_schema=_agent_schema(workspaces, self.config_entry.options))
