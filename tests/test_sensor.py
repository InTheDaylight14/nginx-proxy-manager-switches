"""Test npm switches sensor."""

from pytest_homeassistant_custom_component.common import MockConfigEntry
from homeassistant.helpers import entity_registry as er

from custom_components.npm_switches.const import (
    DOMAIN,
)

from .const import (
    MOCK_CONFIG,
    MOCK_PROXY_HOSTS_LIST,
    MOCK_NPM_URL,
)



async def test_registry_entries(hass, aioclient_mock, bypass_new_token):
    """Tests sensors are registered in the entity registry."""
    entry_id = "test"
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data=MOCK_CONFIG,
        entry_id=entry_id,
        options=None,
        title="npm",
    )

    # Mock the api call to get proxy data, this allows setup to complete successfully.
    aioclient_mock.get(
        MOCK_NPM_URL + "/api/nginx/proxy-hosts",
        json=MOCK_PROXY_HOSTS_LIST,
    )

    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    entity_registry = er.async_get(hass)

    entry = entity_registry.async_get("sensor.npm_proxy_hosts_enabled")
    assert entry.unique_id == entry_id + " Proxy Hosts Enabled"

    entry = entity_registry.async_get("sensor.npm_proxy_hosts_disabled")
    assert entry.unique_id == entry_id + " Proxy Hosts Disabled"


async def test_sensor_states(hass, aioclient_mock, bypass_new_token):
    """Test switch services."""
    # Create a mock entry so we don't have to go through config flow
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data=MOCK_CONFIG,
        entry_id="test",
        options=None,
        title="npm",
    )

    # Mock the api call to get proxy data, this allows setup to complete successfully.
    aioclient_mock.get(
        MOCK_NPM_URL + "/api/nginx/proxy-hosts",
        json=MOCK_PROXY_HOSTS_LIST,
    )

    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    # Retrieve state of the enabled sesnor
    state = hass.states.get("sensor.npm_proxy_hosts_enabled")

    assert state.state == "1"

    # Retrieve state of the disabled sesnor
    state = hass.states.get("sensor.npm_proxy_hosts_disabled")

    assert state.state == "1"
