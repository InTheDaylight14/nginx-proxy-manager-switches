"""Test the button that renews a certificate."""

import asyncio
from unittest.mock import patch

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMockResponse

from custom_components.npm_switches.const import CONF_INCLUDE_CERTS, DOMAIN

from .const import MOCK_CONFIG, MOCK_NPM_URL

NGINX = f"{MOCK_NPM_URL}/api/nginx"
RENEW = f"{NGINX}/certificates/7/renew"
SENSOR = "sensor.npm_certificate_a_com"


def _certificate(expires_on):
    return {
        "id": 7,
        "provider": "letsencrypt",
        "domain_names": ["a.com"],
        "created_on": "2026-01-01 00:00:00",
        "modified_on": "2026-01-01 00:00:00",
        "expires_on": expires_on,
    }


def _mock_lists(aioclient_mock, certificate):
    aioclient_mock.clear_requests()
    for other in ("proxy-hosts", "redirection-hosts", "streams", "dead-hosts"):
        aioclient_mock.get(f"{NGINX}/{other}", json=[])
    aioclient_mock.get(f"{NGINX}/certificates", json=[certificate])


@pytest.fixture(autouse=True)
async def setup_entry(hass, aioclient_mock, bypass_new_token):
    """Set up the integration with one certificate."""
    _mock_lists(aioclient_mock, _certificate("2027-01-01 00:00:00"))
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=MOCK_CONFIG,
        options={CONF_INCLUDE_CERTS: True},
        title="test:81",
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def _press(hass):
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": "button.npm_renew_certificate_a_com"},
        blocking=True,
    )


async def test_slow_renewal_updates_sensor(hass, aioclient_mock):
    """A renewal may outlast the normal timeout, and answers with the certificate."""
    renewed = _certificate("2027-04-01 00:00:00")

    async def _renew(*_):
        await asyncio.sleep(0.2)
        return AiohttpClientMockResponse("POST", RENEW, json=renewed)

    _mock_lists(aioclient_mock, renewed)
    aioclient_mock.post(RENEW, side_effect=_renew)

    with patch("custom_components.npm_switches.api.TIMEOUT", 0.05):
        await _press(hass)

    assert hass.states.get(SENSOR).state.startswith("2027-04-01")


async def test_failed_renewal_raises(hass, aioclient_mock):
    """A renewal that fails in NPM is reported."""
    aioclient_mock.post(
        RENEW,
        status=500,
        json={"error": {"code": 500, "message": "Internal Error"}},
    )

    with pytest.raises(HomeAssistantError, match="Internal Error"):
        await _press(hass)


async def test_unreachable_npm_is_noticed_quickly(hass, aioclient_mock):
    """Only the answer may take long, not the connection."""
    aioclient_mock.post(RENEW, json=_certificate("2027-04-01 00:00:00"))
    session = async_get_clientsession(hass)

    with patch.object(session, "post", wraps=session.post) as post:
        await _press(hass)

    timeout = post.call_args.kwargs["timeout"]
    assert timeout.total == 900
    assert timeout.sock_connect == 10
