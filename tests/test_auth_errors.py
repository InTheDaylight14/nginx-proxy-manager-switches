"""Login server errors (#33) and tokens rejected with 400/500 (#37)."""
from datetime import timedelta

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMockResponse,
)

from custom_components.npm_switches.api import (
    NpmSwitchesApiClient,
    NpmSwitchesAuthError,
    NpmSwitchesConnectionError,
    NpmSwitchesTwoFactorRequiredError,
)
from custom_components.npm_switches.const import DOMAIN

from .const import MOCK_CONFIG, MOCK_NPM_URL, MOCK_PROXY_HOSTS_LIST

TOKENS = MOCK_NPM_URL + "/api/tokens"
HOSTS = MOCK_NPM_URL + "/api/nginx/proxy-hosts"
INTERNAL = {"error": {"code": 500, "message": "Internal Error"}}


@pytest.fixture(name="client")
def client_fixture(hass):
    client = NpmSwitchesApiClient("u", "p", MOCK_NPM_URL, async_get_clientsession(hass))
    client._token = "old"
    client._headers = {"Authorization": "Bearer old"}
    client._token_expires = dt.utcnow() + timedelta(days=30)
    return client


def _new_token():
    expires = (dt.utcnow() + timedelta(days=30)).isoformat()
    return {"token": "new", "expires": expires}


def _hosts_reject_old_token(aioclient_mock, client, status):
    """Answer the proxy host list with an error until the token changes."""

    async def respond(*_):
        if client._token == "old":
            return AiohttpClientMockResponse("GET", HOSTS, status=status, json=INTERNAL)
        return AiohttpClientMockResponse("GET", HOSTS, json=MOCK_PROXY_HOSTS_LIST)

    aioclient_mock.get(HOSTS, side_effect=respond)


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_login_server_error_is_not_auth_failure(client, aioclient_mock, status):
    aioclient_mock.post(TOKENS, status=status, json=INTERNAL)
    with pytest.raises(NpmSwitchesConnectionError):
        await client.async_get_new_token()


async def test_wrong_password_is_still_auth_failure(client, aioclient_mock):
    aioclient_mock.post(TOKENS, status=400, json={"error": {"message": "Bad login"}})
    with pytest.raises(NpmSwitchesAuthError):
        await client.async_get_new_token()


async def test_setup_retries_when_login_returns_500(hass, aioclient_mock):
    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    entry.add_to_hass(hass)
    aioclient_mock.post(TOKENS, status=500, json=INTERNAL)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert not hass.config_entries.flow.async_progress()


@pytest.mark.parametrize("status", [400, 500])
async def test_rejected_token_triggers_login(client, aioclient_mock, status):
    _hosts_reject_old_token(aioclient_mock, client, status)
    aioclient_mock.get(TOKENS, status=status, json=INTERNAL)
    aioclient_mock.post(TOKENS, json=_new_token())
    hosts = await client.get_proxy_hosts()
    assert client._token == "new"
    assert len(hosts) == len(MOCK_PROXY_HOSTS_LIST)


async def test_genuine_error_does_not_log_in(client, aioclient_mock):
    """If the token still refreshes, a 500 is just a failed request."""
    aioclient_mock.get(HOSTS, status=500, json=INTERNAL)
    aioclient_mock.get(TOKENS, json=_new_token())
    with pytest.raises(NpmSwitchesConnectionError):
        await client.get_proxy_hosts()
    assert not [c for c in aioclient_mock.mock_calls if c[0] == "POST"]


async def test_outage_keeps_the_old_token(client, aioclient_mock):
    """Everything failing must not discard a token that may still be valid."""
    for url in (HOSTS, TOKENS):
        aioclient_mock.get(url, status=500, json=INTERNAL)
    aioclient_mock.post(TOKENS, status=500, json=INTERNAL)
    with pytest.raises(NpmSwitchesConnectionError):
        await client.get_proxy_hosts()
    assert client._token == "old"


async def test_rejected_token_with_2fa_asks_to_reauthenticate(client, aioclient_mock):
    aioclient_mock.get(HOSTS, status=500, json=INTERNAL)
    aioclient_mock.get(TOKENS, status=500, json=INTERNAL)
    aioclient_mock.post(TOKENS, json={"requires_2fa": True, "challenge_token": "c"})
    with pytest.raises(NpmSwitchesTwoFactorRequiredError):
        await client.get_proxy_hosts()
