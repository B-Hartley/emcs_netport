"""Set up and configure EMCS NetPort accounts."""

from typing import Any

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import EmcsNetportApi, InvalidAuth, NetportError
from .const import (
    CONF_EXTRA_PAGES,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_SUPPRESS_TEST_FIRE,
    CONF_USERNAME,
    DEFAULT_EXTRA_PAGES,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .coordinator import EmcsConfigEntry
from .schemas import PASSWORD_SCHEMA, USER_SCHEMA, options_schema

DEFAULT_OPTIONS = {
    CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
    CONF_EXTRA_PAGES: DEFAULT_EXTRA_PAGES,
}


class EmcsConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Validate access to alarm history before saving credentials."""

    VERSION = 1
    MINOR_VERSION = 3

    async def _validate(self, username: str, password: str) -> str | None:
        if not username or not password:
            return "invalid_auth"
        session = async_create_clientsession(self.hass, auto_cleanup=False)
        api = EmcsNetportApi(session)
        try:
            await api.async_fetch_history(username, password)
        except InvalidAuth:
            return "invalid_auth"
        except NetportError:
            return "cannot_connect"
        finally:
            session.detach()
        return None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Create one entry per account."""
        errors = {}
        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]
            if error := await self._validate(username, password):
                errors["base"] = error
            else:
                await self.async_set_unique_id(username.lower())
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"EMCS NetPort ({username})",
                    data={CONF_USERNAME: username, CONF_PASSWORD: password},
                    options=DEFAULT_OPTIONS.copy(),
                )

        return self.async_show_form(
            step_id="user",
            data_schema=USER_SCHEMA,
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> config_entries.ConfigFlowResult:
        """Reauthenticate the same account."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Verify the replacement password before updating the entry."""
        return await self._async_update_password(
            self._get_reauth_entry(), "reauth_confirm", user_input
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Allow proactive credential rotation for the existing account."""
        return await self._async_update_password(
            self._get_reconfigure_entry(), "reconfigure", user_input
        )

    async def _async_update_password(
        self,
        entry: EmcsConfigEntry,
        step_id: str,
        user_input: dict[str, Any] | None,
    ) -> config_entries.ConfigFlowResult:
        """Validate against the stored account so entity ownership cannot change."""
        errors = {}
        if user_input is not None:
            if error := await self._validate(
                entry.data[CONF_USERNAME], user_input[CONF_PASSWORD]
            ):
                errors["base"] = error
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )
        return self.async_show_form(
            step_id=step_id,
            data_schema=PASSWORD_SCHEMA,
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: EmcsConfigEntry,
    ) -> config_entries.OptionsFlow:
        """Return a flow that applies changes immediately."""
        return EmcsOptionsFlow()


class EmcsOptionsFlow(config_entries.OptionsFlowWithReload):
    """Configure the shared history poll."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Edit polling frequency and history depth."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        options = {**DEFAULT_OPTIONS, **self.config_entry.options}
        return self.async_show_form(
            step_id="init",
            data_schema=options_schema(
                options[CONF_SCAN_INTERVAL],
                options[CONF_EXTRA_PAGES],
                options.get(CONF_SUPPRESS_TEST_FIRE, False),
            ),
        )
