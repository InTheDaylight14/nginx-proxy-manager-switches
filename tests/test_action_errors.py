"""Test that errors NPM reports for an action reach the user."""

from homeassistant.exceptions import HomeAssistantError
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.npm_switches.const import CONF_INCLUDE_ACCESS_LISTS, DOMAIN

from .const import MOCK_CONFIG, MOCK_NPM_URL, MOCK_PROXY_HOSTS_LIST

NGINX = f"{MOCK_NPM_URL}/api/nginx"
PROXY_HOSTS = f"{NGINX}/proxy-hosts"
INTERNAL_ERROR = {
    "status": 500,
    "json": {"error": {"code": 500, "message": "Internal Error"}},
}


def _hosts(*enabled_ids):
    """Return the proxy hosts, with only the given ones enabled."""
    return [
        {**host, "enabled": int(host["id"] in enabled_ids)}
        for host in MOCK_PROXY_HOSTS_LIST
    ]


async def _setup(hass, options=None):
    entry = MockConfigEntry(
        domain=DOMAIN, data=MOCK_CONFIG, options=options, title="test:81"
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    ("action", "path", "entity_id", "enabled_after", "state"),
    [
        pytest.param(
            "turn_on",
            "32/enable",
            "switch.npm_proxy_other_domain_com",
            (32, 33),
            "on",
            id="enable",
        ),
        pytest.param(
            "turn_off",
            "33/disable",
            "switch.npm_proxy_my_domain_com",
            (),
            "off",
            id="disable",
        ),
    ],
)
async def test_failed_switch_raises_and_refreshes(
    hass,
    aioclient_mock,
    bypass_new_token,
    action,
    path,
    entity_id,
    enabled_after,
    state,
):
    """NPM saves the change before it reloads nginx, so it can do both."""
    aioclient_mock.get(PROXY_HOSTS, json=_hosts(33))
    await _setup(hass)
    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{PROXY_HOSTS}/{path}", **INTERNAL_ERROR)
    aioclient_mock.get(PROXY_HOSTS, json=_hosts(*enabled_after))

    with pytest.raises(HomeAssistantError, match="Internal Error"):
        await hass.services.async_call(
            "switch", action, {"entity_id": entity_id}, blocking=True
        )

    assert hass.states.get(entity_id).state == state


@pytest.mark.parametrize(
    ("cached", "action", "path", "message", "state"),
    [
        pytest.param(
            (33,), "turn_on", "enable", "Host is already enabled", "on", id="on"
        ),
        pytest.param(
            (), "turn_off", "disable", "Host is already disabled", "off", id="off"
        ),
        pytest.param(
            (33,), "turn_off", "disable", "Host is already disabled", "off", id="stale"
        ),
    ],
)
async def test_change_already_in_place_succeeds(
    hass, aioclient_mock, bypass_new_token, cached, action, path, message, state
):
    """NPM refuses to enable an enabled host, but the goal is reached."""
    entity_id = "switch.npm_proxy_my_domain_com"
    aioclient_mock.get(PROXY_HOSTS, json=_hosts(*cached))
    await _setup(hass)
    aioclient_mock.post(
        f"{PROXY_HOSTS}/33/{path}",
        status=400,
        json={"error": {"code": 400, "message": message}},
    )

    await hass.services.async_call(
        "switch", action, {"entity_id": entity_id}, blocking=True
    )

    assert hass.states.get(entity_id).state == state


async def test_failed_access_list_change_raises(hass, aioclient_mock, bypass_new_token):
    """Selecting an access list reports errors in the same way."""
    aioclient_mock.clear_requests()
    for other in ("redirection-hosts", "streams", "dead-hosts", "certificates"):
        aioclient_mock.get(f"{NGINX}/{other}", json=[])
    aioclient_mock.get(PROXY_HOSTS, json=_hosts(33))
    aioclient_mock.get(f"{NGINX}/access-lists", json=[{"id": 1, "name": "Home"}])
    aioclient_mock.put(f"{PROXY_HOSTS}/33", **INTERNAL_ERROR)
    await _setup(hass, {CONF_INCLUDE_ACCESS_LISTS: True})
    entity_id = "select.npm_proxy_my_domain_com_access_list"

    with pytest.raises(HomeAssistantError, match="Internal Error"):
        await hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": entity_id, "option": "Home"},
            blocking=True,
        )

    assert hass.states.get(entity_id).state == "Publicly Accessible"
