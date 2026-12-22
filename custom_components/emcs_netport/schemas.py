"""NetPort form schemas for current and older Home Assistant versions."""

from importlib.util import find_spec
from typing import TYPE_CHECKING

from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    CONF_EXTRA_PAGES,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_SUPPRESS_TEST_FIRE,
    CONF_USERNAME,
)

if TYPE_CHECKING or find_spec("probatio") is not None:
    import probatio as vol
else:
    # Older Home Assistant releases use Voluptuous for form schemas.
    import voluptuous as vol

PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))

USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME): TextSelector(),
        vol.Required(CONF_PASSWORD): PASSWORD,
    }
)
PASSWORD_SCHEMA = vol.Schema({vol.Required(CONF_PASSWORD): PASSWORD})


def options_schema(
    interval: int, extra_pages: int, suppress_test_fire: bool = False
) -> vol.Schema:
    """Use the account's saved settings as defaults."""
    return vol.Schema(
        {
            vol.Required(CONF_SCAN_INTERVAL, default=interval): vol.All(
                int, vol.Range(min=15, max=3600)
            ),
            vol.Required(CONF_EXTRA_PAGES, default=extra_pages): vol.All(
                int, vol.Range(min=0, max=10)
            ),
            vol.Required(CONF_SUPPRESS_TEST_FIRE, default=suppress_test_fire): bool,
        }
    )
