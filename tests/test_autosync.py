"""Hosts and certificates added or deleted in NPM are reflected without a reload."""
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.npm_switches.const import (
    CONF_INCLUDE_CERTS,
    CONF_INDLUDE_PROXY,
    DOMAIN,
)

from .const import MOCK_CONFIG, MOCK_NPM_URL, MOCK_PROXY_HOSTS_LIST

HOSTS = MOCK_NPM_URL + "/api/nginx/proxy-hosts"
CERTS = MOCK_NPM_URL + "/api/nginx/certificates"
FIRST = "switch.npm_proxy_my_domain_com"
SECOND = "switch.npm_proxy_other_domain_com"
CERT = {
    "id": 7,
    "provider": "letsencrypt",
    "domain_names": ["a.com"],
    "created_on": "2026-01-01 00:00:00",
    "modified_on": "2026-01-01 00:00:00",
    "expires_on": "2027-01-01 00:00:00",
}


def _serve(aioclient_mock, hosts, certs=()):
    aioclient_mock.clear_requests()
    aioclient_mock.get(HOSTS, json=hosts)
    aioclient_mock.get(CERTS, json=list(certs))
    for path in ("redirection-hosts", "streams", "dead-hosts", "access-lists"):
        aioclient_mock.get(f"{MOCK_NPM_URL}/api/nginx/{path}", json=[])


async def _setup(hass, aioclient_mock, hosts):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={**MOCK_CONFIG, CONF_INCLUDE_CERTS: True},
        entry_id="test",
        title="test:81",
    )
    entry.add_to_hass(hass)
    _serve(aioclient_mock, hosts)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _refresh(hass, entry):
    await hass.data[DOMAIN][entry.entry_id].async_refresh()
    await hass.async_block_till_done()


async def test_host_added_and_deleted(hass, aioclient_mock, bypass_new_token):
    entry = await _setup(hass, aioclient_mock, MOCK_PROXY_HOSTS_LIST[:1])
    assert hass.states.get(FIRST) is not None
    assert hass.states.get(SECOND) is None

    _serve(aioclient_mock, MOCK_PROXY_HOSTS_LIST)
    await _refresh(hass, entry)
    assert hass.states.get(SECOND).state != "unavailable"

    _serve(aioclient_mock, MOCK_PROXY_HOSTS_LIST[1:])
    await _refresh(hass, entry)
    assert hass.states.get(FIRST) is None
    assert er.async_get(hass).async_get(FIRST) is None
    assert hass.states.get(SECOND) is not None

    _serve(aioclient_mock, MOCK_PROXY_HOSTS_LIST)
    await _refresh(hass, entry)
    assert hass.states.get(FIRST).state != "unavailable"


async def test_failed_update_removes_nothing(hass, aioclient_mock, bypass_new_token):
    entry = await _setup(hass, aioclient_mock, MOCK_PROXY_HOSTS_LIST)
    aioclient_mock.clear_requests()
    aioclient_mock.get(HOSTS, json={"error": {"message": "boom"}})
    await _refresh(hass, entry)
    assert er.async_get(hass).async_get(FIRST) is not None
    assert er.async_get(hass).async_get(SECOND) is not None


async def test_host_deleted_while_not_running(hass, aioclient_mock, bypass_new_token):
    """A leftover registry entry is cleared at setup; other entries stay."""
    entry = MockConfigEntry(
        domain=DOMAIN, data=MOCK_CONFIG, entry_id="test", title="test:81"
    )
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    stale = registry.async_get_or_create(
        "switch", DOMAIN, "test_proxy-hosts_999", config_entry=entry
    )
    # Streams are not enabled, so their entries are left alone.
    other = registry.async_get_or_create(
        "switch", DOMAIN, "test_streams_999", config_entry=entry
    )
    _serve(aioclient_mock, MOCK_PROXY_HOSTS_LIST)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert registry.async_get(stale.entity_id) is None
    assert registry.async_get(other.entity_id) is not None


async def test_certificate_added_and_deleted(hass, aioclient_mock, bypass_new_token):
    entry = await _setup(hass, aioclient_mock, MOCK_PROXY_HOSTS_LIST)
    registry = er.async_get(hass)

    def cert_entities():
        return [
            registry.async_get_entity_id("sensor", DOMAIN, "test _cert_ 7"),
            registry.async_get_entity_id("button", DOMAIN, "test _renew_cert_ 7"),
        ]

    assert cert_entities() == [None, None]
    _serve(aioclient_mock, MOCK_PROXY_HOSTS_LIST, [CERT])
    await _refresh(hass, entry)
    assert all(cert_entities())

    _serve(aioclient_mock, MOCK_PROXY_HOSTS_LIST)
    await _refresh(hass, entry)
    assert cert_entities() == [None, None]


async def test_options_change_drops_old_listeners(
    hass, aioclient_mock, bypass_new_token
):
    """After a reload the previous listeners must not keep adding entities."""
    entry = await _setup(hass, aioclient_mock, MOCK_PROXY_HOSTS_LIST[:1])
    old = hass.data[DOMAIN][entry.entry_id]
    hass.config_entries.async_update_entry(
        entry, options={CONF_INDLUDE_PROXY: True, CONF_INCLUDE_CERTS: False}
    )
    await hass.async_block_till_done()

    assert hass.data[DOMAIN][entry.entry_id] is not old
    assert not old._listeners
