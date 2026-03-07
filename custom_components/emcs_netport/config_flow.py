from __future__ import annotations

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback

from .api import EmcsNetportApi
from .const import (
    DOMAIN,
    CONF_USERNAME,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_EXTRA_PAGES,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_EXTRA_PAGES,
)


class EmcsConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}

        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]

            api = EmcsNetportApi(self.hass)
            ok = await api.async_test_login(username, password)

            if ok:
                await self.async_set_unique_id(username.lower())
                self._abort_if_unique_id_configured()

                return self.async_create_entry(
                    title=f"EMCS NetPort ({username})",
                    data={
                        CONF_USERNAME: username,
                        CONF_PASSWORD: password,
                        CONF_SCAN_INTERVAL: user_input.get(
                            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
                        ),
                        CONF_EXTRA_PAGES: user_input.get(
                            CONF_EXTRA_PAGES, DEFAULT_EXTRA_PAGES
                        ),
                    },
                )

            errors["base"] = "auth"

        schema = vol.Schema(
            {
                vol.Required(CONF_USERNAME): str,
                vol.Required(CONF_PASSWORD): str,
                vol.Optional(
                    CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL
                ): vol.All(int, vol.Range(min=15, max=3600)),
                vol.Optional(CONF_EXTRA_PAGES, default=DEFAULT_EXTRA_PAGES): vol.All(
                    int, vol.Range(min=0, max=10)
                ),
            }
        )

        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return EmcsOptionsFlowHandler(config_entry)


class EmcsOptionsFlowHandler(config_entries.OptionsFlow):
    def __init__(self, config_entry):
        self.config_entry = config_entry

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_SCAN_INTERVAL,
                    default=self.config_entry.options.get(
                        CONF_SCAN_INTERVAL,
                        self.config_entry.data.get(
                            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
                        ),
                    ),
                ): vol.All(int, vol.Range(min=15, max=3600)),
                vol.Optional(
                    CONF_EXTRA_PAGES,
                    default=self.config_entry.options.get(
                        CONF_EXTRA_PAGES,
                        self.config_entry.data.get(
                            CONF_EXTRA_PAGES, DEFAULT_EXTRA_PAGES
                        ),
                    ),
                ): vol.All(int, vol.Range(min=0, max=10)),
            }
        )

        return self.async_show_form(step_id="init", data_schema=schema)
