"""Tests for integration_blueprint api."""
import asyncio

import aiohttp
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt
import pytest

from custom_components.npm_switches.api import (
    NpmSwitchesApiClient,
    NpmSwitchesConnectionError,
)

from .const import (
    MOCK_NPM_URL,
    MOCK_PROXY_HOSTS_LIST,
    MOCK_PROXY_HOSTS_DICT,
    MOCK_TOKEN,
)


async def test_api(hass, aioclient_mock, caplog):
    """Test API calls."""

    # To test the api submodule, we first create an instance of our API client
    api = NpmSwitchesApiClient(
        "test", "test", "http://test:81", async_get_clientsession(hass)
    )

    aioclient_mock.post(
        MOCK_NPM_URL + "/api/tokens",
        json=MOCK_TOKEN,
    )

    await api.async_get_new_token()
    assert api._token == MOCK_TOKEN["token"]
    assert api._token_expires == dt.parse_datetime(MOCK_TOKEN["expires"])

    aioclient_mock.get(
        MOCK_NPM_URL + "/api/nginx/proxy-hosts",
        json=MOCK_PROXY_HOSTS_LIST,
    )

    # print(await api.get_proxy_hosts())
    assert await api.get_proxy_hosts() == MOCK_PROXY_HOSTS_DICT

    assert api.get_npm_url == MOCK_NPM_URL


@pytest.mark.parametrize(
    ("method", "failure"),
    [
        pytest.param("put", asyncio.TimeoutError, id="timeout"),
        pytest.param("post", aiohttp.ClientError, id="client-error"),
        pytest.param("post", TypeError, id="unreadable"),
    ],
)
async def test_failed_request_raises(hass, aioclient_mock, method, failure):
    """Callers get one exception type, whatever went wrong."""
    api = NpmSwitchesApiClient(
        "test", "test", MOCK_NPM_URL, async_get_clientsession(hass)
    )
    aioclient_mock.post(
        MOCK_NPM_URL + "/api/tokens",
        json={**MOCK_TOKEN, "expires": "2999-01-01T00:00:00.000Z"},
    )
    url = MOCK_NPM_URL + "/api/test"
    aioclient_mock.request(method, url, exc=failure)
    with pytest.raises(NpmSwitchesConnectionError):
        await api.api_wrapper(method, url)


async def test_html_answer_is_not_reported_as_unreachable(hass, aioclient_mock):
    """aiohttp's error for an HTML body is also a ClientError."""
    api = NpmSwitchesApiClient(
        "test", "test", MOCK_NPM_URL, async_get_clientsession(hass)
    )
    url = MOCK_NPM_URL + "/api/tokens"
    # The mocked response decodes any content type, so raise what aiohttp would.
    aioclient_mock.post(url, exc=aiohttp.ContentTypeError(None, (), status=502))
    with pytest.raises(
        NpmSwitchesConnectionError, match=r"unreadable answer .*\(HTTP 502\)"
    ):
        await api.async_get_new_token()
