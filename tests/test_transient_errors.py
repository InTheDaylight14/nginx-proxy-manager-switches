"""Test NPM 502/HTML responses don't wipe cached data or surface TypeErrors."""
from datetime import timedelta
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt

from custom_components.npm_switches.api import (
    NpmSwitchesApiClient,
    NpmSwitchesConnectionError,
)

from .const import MOCK_NPM_URL, MOCK_PROXY_HOSTS_LIST

URL = MOCK_NPM_URL + "/api/nginx/proxy-hosts"
BAD_GATEWAY = {"status": 502, "text": "<html>Bad Gateway</html>", "headers": {"content-type": "text/html"}}


@pytest.fixture(name="client")
def client_fixture(hass):
    client = NpmSwitchesApiClient("u", "p", MOCK_NPM_URL, async_get_clientsession(hass))
    client._token = "t"
    client._headers = {}
    client._token_expires = dt.utcnow() + timedelta(days=30)
    return client


@pytest.fixture(autouse=True)
def no_sleep():
    with patch("custom_components.npm_switches.api.asyncio.sleep") as sleep:
        yield sleep


async def test_502_retried_once_then_succeeds(client, aioclient_mock, no_sleep):
    """A single 502 is absorbed by the retry."""
    responses = [
        AiohttpClientMockResponse("GET", URL, status=502, text="<html>Bad Gateway</html>", headers={"content-type": "text/html"}),
        AiohttpClientMockResponse("GET", URL, json=MOCK_PROXY_HOSTS_LIST),
    ]

    async def _next(*_):
        return responses.pop(0)

    aioclient_mock.get(URL, side_effect=_next)
    hosts = await client.get_proxy_hosts()
    assert set(hosts) == {str(h["id"]) for h in MOCK_PROXY_HOSTS_LIST}
    assert aioclient_mock.call_count == 2
    no_sleep.assert_awaited_once()


async def test_persistent_502_keeps_cached_data(client, aioclient_mock):
    """After a failed refresh the last known hosts and counts remain."""
    aioclient_mock.get(URL, json=MOCK_PROXY_HOSTS_LIST)
    await client.get_proxy_hosts()
    before = dict(client.proxy_hosts_data)
    counts = (client.num_proxy_enabled, client.num_proxy_disabled)

    aioclient_mock.clear_requests()
    aioclient_mock.get(URL, **BAD_GATEWAY)
    with pytest.raises(NpmSwitchesConnectionError):
        await client.get_proxy_hosts()

    assert aioclient_mock.call_count == 2  # original try + one retry
    assert client.proxy_hosts_data == before
    assert (client.num_proxy_enabled, client.num_proxy_disabled) == counts


async def test_non_json_body_raises_connection_error(client, aioclient_mock):
    """An HTML 200/other body is a connection error, not a TypeError."""
    aioclient_mock.get(URL, status=200, text="<html></html>", headers={"content-type": "text/html"})
    with pytest.raises(NpmSwitchesConnectionError):
        await client.get_proxy_hosts()
    assert client.proxy_hosts_data is None


async def test_error_dict_for_hosts_raises(client, aioclient_mock):
    """A JSON error object where a list is expected is rejected."""
    aioclient_mock.get(URL, json={"error": {"message": "Forbidden"}})
    with pytest.raises(NpmSwitchesConnectionError):
        await client.get_proxy_hosts()


async def test_access_list_error_dict_still_tolerated(client, aioclient_mock):
    """Access lists keep their existing 'log and return empty' handling."""
    aioclient_mock.get(
        MOCK_NPM_URL + "/api/nginx/access-lists",
        json={"error": {"message": "Forbidden"}},
    )
    assert await client.get_access_lists() == {}
