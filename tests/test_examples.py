"""Check the documented automations with Home Assistant's editor validator."""

import re
from pathlib import Path

import yaml
from homeassistant.components.automation.config import async_validate_config_item


async def test_automation_examples(hass):
    """Validate every YAML automation in the README."""
    readme = (Path(__file__).parents[1] / "README.md").read_text()
    examples = re.findall(r"```yaml\n(.*?)```", readme, re.DOTALL)
    assert examples
    for example in examples:
        assert await async_validate_config_item(
            hass, "automation", yaml.safe_load(example)
        )
