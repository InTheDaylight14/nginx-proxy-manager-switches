"""Test legacy unique id migration."""
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.npm_switches.const import DOMAIN

from .const import MOCK_CONFIG, MOCK_NPM_URL, MOCK_PROXY_HOSTS_LIST


async def test_legacy_unique_ids_migrated(hass, aioclient_mock, bypass_new_token):
    """Legacy ids are rewritten in place and keep their entity_id."""
    entry_id = "test"
    config_entry = MockConfigEntry(
        domain=DOMAIN, data=MOCK_CONFIG, entry_id=entry_id, options=None, title="npm"
    )
    config_entry.add_to_hass(hass)

    registry = er.async_get(hass)
    legacy = registry.async_get_or_create(
        "switch",
        DOMAIN,
        f"{entry_id} Proxy My domain com",
        config_entry=config_entry,
        suggested_object_id="192_168_1_10_81_proxy_my_domain_com",
    )

    aioclient_mock.get(
        MOCK_NPM_URL + "/api/nginx/proxy-hosts", json=MOCK_PROXY_HOSTS_LIST
    )
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    migrated = registry.async_get(legacy.entity_id)
    assert migrated.unique_id == f"{entry_id}_proxy-hosts_{MOCK_PROXY_HOSTS_LIST[0]['id']}"
    assert migrated.entity_id == "switch.192_168_1_10_81_proxy_my_domain_com"
    assert registry.async_get("switch.npm_proxy_other_domain_com") is not None
    assert hass.states.get(legacy.entity_id) is not None


async def test_duplicate_legacy_name_first_host_wins(hass, aioclient_mock, bypass_new_token):
    """Two hosts that shared a legacy id: only the first inherits the entity."""
    entry_id = "test"
    config_entry = MockConfigEntry(
        domain=DOMAIN, data=MOCK_CONFIG, entry_id=entry_id, options=None, title="npm"
    )
    config_entry.add_to_hass(hass)
    hosts = [dict(h) for h in MOCK_PROXY_HOSTS_LIST]
    hosts[1]["domain_names"] = hosts[0]["domain_names"]
    registry = er.async_get(hass)
    legacy = registry.async_get_or_create(
        "switch", DOMAIN, f"{entry_id} Proxy My domain com", config_entry=config_entry
    )
    aioclient_mock.get(MOCK_NPM_URL + "/api/nginx/proxy-hosts", json=hosts)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert registry.async_get(legacy.entity_id).unique_id == f"{entry_id}_proxy-hosts_{hosts[0]['id']}"
    assert registry.async_get_entity_id("switch", DOMAIN, f"{entry_id}_proxy-hosts_{hosts[1]['id']}")
