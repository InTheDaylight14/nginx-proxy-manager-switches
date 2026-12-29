"""Test how an unreachable NPM is reported."""

from homeassistant.config_entries import SOURCE_USER
from homeassistant.exceptions import HomeAssistantError
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.npm_switches.const import CONF_INCLUDE_ACCESS_LISTS, DOMAIN

from .const import MOCK_CONFIG, MOCK_NPM_URL, MOCK_PROXY_HOSTS_LIST

PROXY_HOSTS = f"{MOCK_NPM_URL}/api/nginx/proxy-hosts"
SWITCH = "switch.npm_proxy_my_domain_com"


@pytest.fixture(name="entry")
async def entry_fixture(hass, aioclient_mock, bypass_new_token):
    """Set up the integration while NPM is reachable."""
    aioclient_mock.get(PROXY_HOSTS, json=MOCK_PROXY_HOSTS_LIST)
    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, title="test:81")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(SWITCH).state == "on"
    return entry


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(
            {
                "status": 502,
                "text": "<html>Bad Gateway</html>",
                "headers": {"content-type": "text/html"},
            },
            id="html",
        ),
        pytest.param({"exc": TimeoutError()}, id="timeout"),
    ],
)
async def test_switch_action_raises(hass, aioclient_mock, entry, failure):
    """The user gets an error instead of an internal AttributeError."""
    aioclient_mock.post(f"{PROXY_HOSTS}/33/disable", **failure)

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "switch", "turn_off", {"entity_id": SWITCH}, blocking=True
        )

    assert hass.states.get(SWITCH).state == "on"


async def test_outage_is_logged_once(hass, aioclient_mock, entry, caplog):
    """Failed polls make entities unavailable without filling the log."""
    aioclient_mock.clear_requests()
    aioclient_mock.get(PROXY_HOSTS, exc=TimeoutError())
    caplog.clear()

    for _ in range(3):
        await hass.data[DOMAIN][entry.entry_id].async_refresh()

    assert hass.states.get(SWITCH).state == "unavailable"
    errors = [
        record
        for record in caplog.records
        if record.levelname == "ERROR" and record.name.startswith("custom_components")
    ]
    assert len(errors) == 1


async def test_access_list_change_raises(hass, aioclient_mock, bypass_new_token):
    """An unreadable answer to an access list change is reported too."""
    aioclient_mock.clear_requests()
    nginx = f"{MOCK_NPM_URL}/api/nginx"
    for other in ("redirection-hosts", "streams", "dead-hosts", "certificates"):
        aioclient_mock.get(f"{nginx}/{other}", json=[])
    aioclient_mock.get(PROXY_HOSTS, json=MOCK_PROXY_HOSTS_LIST)
    aioclient_mock.get(f"{nginx}/access-lists", json=[{"id": 1, "name": "Home"}])
    aioclient_mock.put(f"{PROXY_HOSTS}/33", status=502, text="<html>Bad Gateway</html>")
    entry = MockConfigEntry(
        domain=DOMAIN, data={**MOCK_CONFIG, CONF_INCLUDE_ACCESS_LISTS: True}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    with pytest.raises(HomeAssistantError, match="NPM sent an unreadable answer"):
        await hass.services.async_call(
            "select",
            "select_option",
            {
                "entity_id": "select.npm_proxy_my_domain_com_access_list",
                "option": "Home",
            },
            blocking=True,
        )


async def test_config_flow_logs_the_reason(hass, aioclient_mock, caplog):
    """The form only says "cannot connect", so the log has to say why."""
    aioclient_mock.post(f"{MOCK_NPM_URL}/api/tokens", exc=TimeoutError())
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], dict(MOCK_CONFIG)
    )
    assert result["errors"] == {"base": "cannot_connect"}
    assert f"Timeout waiting for NPM at {MOCK_NPM_URL}" in caplog.text
