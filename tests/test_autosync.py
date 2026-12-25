"""Hosts and certificates added or deleted in NPM are reflected without a reload."""
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.npm_switches.const import (
    CONF_AUTO_ADD_HOSTS,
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


async def _setup(hass, aioclient_mock, hosts, **data):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={**MOCK_CONFIG, CONF_INCLUDE_CERTS: True, **data},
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
    assert hass.states.get(FIRST).state == "unavailable"
    assert er.async_get(hass).async_get(FIRST) is not None  # kept, not removed

    _serve(aioclient_mock, MOCK_PROXY_HOSTS_LIST)
    await _refresh(hass, entry)
    assert hass.states.get(FIRST).state != "unavailable"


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
    for entity_id in cert_entities():
        assert hass.states.get(entity_id).state == "unavailable"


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


async def test_auto_add_disabled(hass, aioclient_mock, bypass_new_token):
    """With auto add off, new hosts wait for a reload."""
    entry = await _setup(
        hass, aioclient_mock, MOCK_PROXY_HOSTS_LIST[:1], **{CONF_AUTO_ADD_HOSTS: False}
    )
    _serve(aioclient_mock, MOCK_PROXY_HOSTS_LIST)
    await _refresh(hass, entry)
    assert hass.states.get(SECOND) is None

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(SECOND) is not None
