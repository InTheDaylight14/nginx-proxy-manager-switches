"""Sample API Client."""

import logging
import asyncio
from collections.abc import Callable
from datetime import timedelta, timezone
import functools

# from typing import Optional
# from datetime import datetime
import aiohttp

from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt

TIMEOUT = 10
# NPM answers a renewal only when certbot is done, and allows it 15 minutes.
RENEW_TIMEOUT = 900
# NPM briefly answers 502/503/504 (HTML) while its backend or nginx reloads.
TRANSIENT_STATUSES = (502, 503, 504)
TRANSIENT_RETRY_DELAY = 1
# NPM can answer these, not 401, for a token it no longer accepts.
SUSPECT_TOKEN_STATUSES = (400, 500)


_LOGGER: logging.Logger = logging.getLogger(__package__)

HEADERS = {"Content-type": "application/json; charset=UTF-8"}


class NpmSwitchesConnectionError(Exception):
    """Connection or timeout error communicating with NPM."""


class NpmSwitchesApiError(Exception):
    """NPM answered that it could not carry out the request."""


class NpmSwitchesAuthError(Exception):
    """Authentication error with NPM."""


class NpmSwitchesTwoFactorRequiredError(NpmSwitchesAuthError):
    """NPM requires 2FA verification."""

    def __init__(
        self,
        challenge_token: str,
        message: str = "Two-factor authentication required",
    ) -> None:
        """Store challenge token for second-step 2FA verification."""
        super().__init__(message)
        self.challenge_token = challenge_token


class NpmSwitchesInvalidTwoFactorError(NpmSwitchesAuthError):
    """2FA verification code was rejected."""


class _TokenRejected(Exception):
    """Internal: NPM answered HTTP 401 to an authenticated request."""


def _parse_expires(value: str | None):
    """Parse an ISO expiry into an aware datetime (expired now if invalid)."""
    parsed = dt.parse_datetime(value) if value else None
    if parsed is None:
        return dt.utcnow()
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _error_message(response) -> str:
    """Return the message of an NPM error body."""
    error = response.get("error") if isinstance(response, dict) else None
    if isinstance(error, dict) and error.get("message"):
        return error["message"]
    return "unexpected response"


def _raise_ha_error(func):
    """Surface failures of user actions as clean Home Assistant errors."""

    @functools.wraps(func)
    async def wrapper(*args, **kwargs):
        try:
            return await func(*args, **kwargs)
        except NpmSwitchesAuthError as exception:
            raise HomeAssistantError(
                f"NPM authentication failed, re-authentication required: {exception}"
            ) from exception
        except (NpmSwitchesApiError, NpmSwitchesConnectionError) as exception:
            raise HomeAssistantError(str(exception)) from exception

    return wrapper


class NpmSwitchesApiClient:
    """Handle api calls to NPM instance."""

    def __init__(
        self,
        username: str,
        password: str,
        npm_url: str,
        session: aiohttp.ClientSession,
        token: str | None = None,
        token_expires: str | None = None,
        on_token_update: Callable[[str, str], None] | None = None,
    ) -> None:
        """NPM API Client."""
        self._username = username
        self._password = password
        self._session = session
        self._npm_url = npm_url
        self._on_token_update = on_token_update
        self._token = token
        self._token_expires_iso = token_expires
        self._token_expires = _parse_expires(token_expires)
        self._auth_lock = asyncio.Lock()
        self._headers = {"Authorization": "Bearer " + token} if token else None
        self.proxy_hosts_data = None
        self.redir_hosts_data = None
        self.stream_hosts_data = None
        self.dead_hosts_data = None
        self.certificates_data = None
        self.access_lists_data = None
        self.num_proxy_enabled = 0
        self.num_proxy_disabled = 0
        self.num_redir_enabled = 0
        self.num_redir_disabled = 0
        self.num_stream_enabled = 0
        self.num_stream_disabled = 0
        self.num_dead_enabled = 0
        self.num_dead_disabled = 0

    async def async_get_data(self) -> dict:
        """Get data from the API."""
        url = "http://test:81"
        return await self.api_wrapper("get", url)

    # async def async_set_title(self, value: str) -> None:
    #     """Get data from the API."""
    #     url = "https://jsonplaceholder.typicode.com/posts/1"
    #     await self.api_wrapper("patch", url, data={"title": value}, headers=HEADERS)

    async def _get_list(self, path: str, allow_error_dict: bool = False):
        """GET an NPM list endpoint, raising if the response isn't usable.

        Callers replace their cached data only after this returns, so a failed
        poll never wipes what was last known.
        """
        if self._token is None:
            await self.async_get_new_token()
        url = f"{self._npm_url}/api/nginx/{path}"
        response = await self.api_wrapper("get", url, headers=self._headers)
        if isinstance(response, list) or (
            allow_error_dict and isinstance(response, dict)
        ):
            return response
        raise NpmSwitchesConnectionError(f"Unexpected response from {url}")

    async def get_proxy_hosts(self) -> list():
        """Get a list of proxy-hosts."""
        proxy_hosts_list = await self._get_list("proxy-hosts")
        self.num_proxy_enabled = 0
        self.num_proxy_disabled = 0
        self.proxy_hosts_data = {}
        for proxy in proxy_hosts_list:
            self.proxy_hosts_data[str(proxy["id"])] = proxy
            if proxy["enabled"] == 1:
                self.num_proxy_enabled += 1
            else:
                self.num_proxy_disabled += 1

        return self.proxy_hosts_data

    async def get_redirection_hosts(self) -> list():
        """Get a list of redirection hosts."""
        redirection_hosts_list = await self._get_list("redirection-hosts")
        self.num_redir_enabled = 0
        self.num_redir_disabled = 0

        self.redir_hosts_data = {}
        for redirection in redirection_hosts_list:
            self.redir_hosts_data[str(redirection["id"])] = redirection
            if redirection["enabled"] == 1:
                self.num_redir_enabled += 1
            else:
                self.num_redir_disabled += 1
        return self.redir_hosts_data

    async def get_stream_hosts(self) -> list():
        """Get a list of stream hosts."""
        stream_hosts_list = await self._get_list("streams")
        self.num_stream_enabled = 0
        self.num_stream_disabled = 0

        self.stream_hosts_data = {}
        for stream in stream_hosts_list:
            self.stream_hosts_data[str(stream["id"])] = stream
            if stream["enabled"] == 1:
                self.num_stream_enabled += 1
            else:
                self.num_stream_disabled += 1
        return self.stream_hosts_data

    async def get_dead_hosts(self) -> list():
        """Get a list of stream hosts."""
        dead_hosts_list = await self._get_list("dead-hosts")
        self.num_dead_enabled = 0
        self.num_dead_disabled = 0

        self.dead_hosts_data = {}
        for dead in dead_hosts_list:
            self.dead_hosts_data[str(dead["id"])] = dead
            if dead["enabled"] == 1:
                self.num_dead_enabled += 1
            else:
                self.num_dead_disabled += 1
        return self.dead_hosts_data

    async def get_host(self, host_id: int, host_type: str) -> dict:
        """Get a host by id and type.
        Host Type: proxy-hosts, redirection-hosts, streams, dead-hosts"""
        if host_type == "proxy-hosts":
            return self.proxy_hosts_data[host_id]
        elif host_type == "redirection-hosts":
            return self.redir_hosts_data[host_id]
        elif host_type == "streams":
            return self.stream_hosts_data[host_id]
        elif host_type == "dead-hosts":
            return self.dead_hosts_data[host_id]
        else:
            return None

    @property
    def token(self) -> str | None:
        """Return the current JWT token."""
        return self._token

    @property
    def token_expires_iso(self) -> str | None:
        """Return the ISO expiration timestamp for the current JWT token."""
        return self._token_expires_iso

    def _set_token(self, token: str, expires_iso: str) -> None:
        """Update stored token, expiration, headers, and notify listener."""
        self._token = token
        self._token_expires_iso = expires_iso
        self._token_expires = _parse_expires(expires_iso)
        self._headers = {
            "Authorization": "Bearer " + self._token,
        }
        if self._on_token_update is not None:
            self._on_token_update(token, expires_iso)

    async def async_get_new_token(self) -> None:
        """Get a new token, raising NpmSwitchesTwoFactorRequiredError if 2FA is enabled."""
        url = self._npm_url + "/api/tokens"
        response = await self.api_wrapper(
            "token",
            url,
            data={
                "identity": self._username,
                "secret": self._password,
            },
        )

        if not isinstance(response, dict):
            raise NpmSwitchesAuthError("Unexpected response from NPM /api/tokens")

        if "error" in response:
            message = response["error"].get("message", "Authentication failed")
            raise NpmSwitchesAuthError(message)

        if response.get("requires_2fa"):
            challenge_token = response.get("challenge_token")
            if not challenge_token:
                raise NpmSwitchesAuthError(
                    "NPM requested 2FA without a challenge token"
                )
            raise NpmSwitchesTwoFactorRequiredError(challenge_token)

        if "token" not in response or "expires" not in response:
            raise NpmSwitchesAuthError("NPM token response missing token or expires")

        self._set_token(response["token"], response["expires"])

    async def async_verify_2fa(self, challenge_token: str, code: str) -> None:
        """Exchange a 2FA challenge token and 6-digit code for a full JWT."""
        tfa_url = self._npm_url + "/api/tokens/2fa"
        response = await self.api_wrapper(
            "token",
            tfa_url,
            data={
                "challenge_token": challenge_token,
                "code": code.strip(),
            },
        )
        if not isinstance(response, dict):
            raise NpmSwitchesInvalidTwoFactorError(
                "Unexpected response from NPM /api/tokens/2fa"
            )
        if "error" in response or "token" not in response or "expires" not in response:
            message = (
                response["error"].get("message", "2FA verification failed")
                if isinstance(response.get("error"), dict)
                else "2FA verification failed"
            )
            raise NpmSwitchesInvalidTwoFactorError(message)

        self._set_token(response["token"], response["expires"])

    async def async_refresh_token(self) -> bool:
        """Proactively refresh an active JWT via GET /api/tokens without 2FA."""
        if not self._token or not self._headers:
            return False
        url = self._npm_url + "/api/tokens"
        try:
            response = await self.api_wrapper(
                "token_refresh", url, headers=self._headers
            )
        except NpmSwitchesConnectionError as exception:
            _LOGGER.debug("Could not refresh the NPM token: %s", exception)
            return False
        if isinstance(response, dict) and "token" in response and "expires" in response:
            self._set_token(response["token"], response["expires"])
            return True
        return False

    async def async_check_token_expiration(self) -> None:
        """Check if token expired or is nearing expiration."""
        async with self._auth_lock:
            utcnow = dt.utcnow()

            if self._token is not None and utcnow < self._token_expires:
                if utcnow >= self._token_expires - timedelta(hours=12):
                    # Best effort: the current token is still valid, so a failed
                    # refresh must not force a full login (which needs 2FA).
                    # It is retried on the next call.
                    await self.async_refresh_token()
                return

            await self.async_get_new_token()

    @_raise_ha_error
    async def enable_host(self, host_id: str, host_type: str) -> None:
        """Enable the passed host
        Host Type: proxy-hosts, redirection-hosts, streams, dead-hosts"""
        await self._set_host_enabled(host_id, host_type, True)

    @_raise_ha_error
    async def disable_host(self, host_id: str, host_type: str) -> None:
        """Disable the passed host.
        Host Type: proxy-hosts, redirection-hosts, streams, dead-hosts"""
        await self._set_host_enabled(host_id, host_type, False)

    async def _set_host_enabled(
        self, host_id: str, host_type: str, enabled: bool
    ) -> None:
        """Enable or disable a host, raising if NPM did not confirm it."""
        action = "enable" if enabled else "disable"
        url = f"{self._npm_url}/api/nginx/{host_type}/{host_id}/{action}"
        response = await self.api_wrapper("post", url, headers=self._headers)
        # NPM refuses a change that is already in place, e.g. "Host is already
        # enabled". Turning on what is already on must not fail an automation.
        if response is True or str(_error_message(response)).endswith(
            f"is already {action}d"
        ):
            host = await self.get_host(host_id, host_type)
            host["enabled"] = int(enabled)
        else:
            raise NpmSwitchesApiError(
                f"NPM could not {action} {host_type} {host_id}: "
                f"{_error_message(response)}"
            )

    def has_host(self, host_id: str, host_type: str) -> bool:
        """Return True if the host was in the last successful fetch."""
        return host_id in (self._hosts_by_type(host_type) or {})

    def is_host_enabled(self, host_id: str, host_type: str) -> bool:
        """Return True if the proxy is enabled.
        Host Type: proxy-hosts, redirection-hosts, streams, dead-hosts"""
        host = (self._hosts_by_type(host_type) or {}).get(host_id)
        return host is not None and host["enabled"] == 1

    def _hosts_by_type(self, host_type: str) -> dict | None:
        return {
            "proxy-hosts": self.proxy_hosts_data,
            "redirection-hosts": self.redir_hosts_data,
            "streams": self.stream_hosts_data,
            "dead-hosts": self.dead_hosts_data,
        }.get(host_type)

    async def get_certificates(self) -> list():
        """Get a list of cirtificates."""
        certificate_list = await self._get_list("certificates")

        self.certificates_data = {}
        for cert in certificate_list:
            self.certificates_data[str(cert["id"])] = cert

        return self.certificates_data

    def get_certificate(self, certificate_id: int) -> dict:
        """Get a single certificate"""
        return self.certificates_data[certificate_id]

    @_raise_ha_error
    async def renew_certificate(self, certificate_id: int) -> None:
        """Renew the passed certificate"""
        url = (
            self._npm_url + "/api/nginx/certificates/" + str(certificate_id) + "/renew"
        )
        response = await self.api_wrapper(
            "post", url, headers=self._headers, timeout=RENEW_TIMEOUT
        )
        if isinstance(response, dict) and "error" in response:
            raise NpmSwitchesApiError(
                f"NPM could not renew certificate: {_error_message(response)}"
            )

    async def get_access_lists(self) -> dict:
        """Get a list of access-lists."""
        access_lists_list = await self._get_list("access-lists", allow_error_dict=True)

        self.access_lists_data = {}
        if isinstance(access_lists_list, list):
            for al in access_lists_list:
                self.access_lists_data[str(al["id"])] = al
        elif isinstance(access_lists_list, dict) and "error" in access_lists_list:
            _LOGGER.error(
                "Error fetching access lists. Error message: '%s'",
                access_lists_list["error"].get("message"),
            )

        return self.access_lists_data

    def get_access_list(self, access_list_id: int | str) -> dict | None:
        """Get an access list by id."""
        if self.access_lists_data is None:
            return None
        return self.access_lists_data.get(str(access_list_id))

    @_raise_ha_error
    async def set_proxy_host_access_list(
        self, host_id: str, access_list_id: int
    ) -> dict | None:
        """Set access list for a proxy host."""
        host = (
            self.proxy_hosts_data.get(str(host_id)) if self.proxy_hosts_data else None
        )
        if not host:
            host = await self.get_host(str(host_id), "proxy-hosts")
        if not host:
            _LOGGER.error("Proxy host %s not found", host_id)
            return None

        allowed_fields = [
            "domain_names",
            "forward_scheme",
            "forward_host",
            "forward_port",
            "certificate_id",
            "ssl_forced",
            "hsts_enabled",
            "hsts_subdomains",
            "trust_forwarded_proto",
            "http2_support",
            "block_exploits",
            "caching_enabled",
            "allow_websocket_upgrade",
            "access_list_id",
            "advanced_config",
            "enabled",
            "meta",
            "locations",
        ]
        payload = {k: host[k] for k in allowed_fields if k in host}
        payload["access_list_id"] = int(access_list_id)

        url = f"{self._npm_url}/api/nginx/proxy-hosts/{host_id}"
        response = await self.api_wrapper(
            "put", url, data=payload, headers=self._headers
        )

        if response and isinstance(response, dict) and "id" in response:
            if self.proxy_hosts_data is not None:
                self.proxy_hosts_data[str(host_id)] = response
            return response
        raise NpmSwitchesApiError(
            f"NPM could not set the access list of proxy host {host_id}: "
            f"{_error_message(response)}"
        )

    @property
    def get_num_proxy_enabled(self) -> int:
        """Return the num enabled proxy hosts."""
        return self.num_proxy_enabled

    @property
    def get_num_proxy_disabled(self) -> int:
        """Return the num disabled proxy hosts."""
        return self.num_proxy_disabled

    @property
    def get_npm_url(self) -> str:
        """Return the npm url."""
        return self._npm_url

    async def api_wrapper(
        self,
        method: str,
        url: str,
        data: dict = None,
        headers: dict = None,
        _retry: bool = True,
        timeout: float | None = None,
    ) -> dict:
        """Send a request to the API and return the decoded answer.

        Raises NpmSwitchesConnectionError when there is no usable answer.
        """
        if method not in ("token", "token_refresh"):
            await self.async_check_token_expiration()
            headers = self._headers

        try:
            async with asyncio.timeout(timeout or TIMEOUT):
                if method in ("get", "token_refresh"):
                    response = await self._session.get(url, headers=headers)
                    if method == "get" and response.status in TRANSIENT_STATUSES:
                        _LOGGER.debug(
                            "NPM returned HTTP %s for %s, retrying once",
                            response.status,
                            url,
                        )
                        await asyncio.sleep(TRANSIENT_RETRY_DELAY)
                        response = await self._session.get(url, headers=headers)
                        if response.status in TRANSIENT_STATUSES:
                            raise NpmSwitchesConnectionError(
                                f"NPM returned HTTP {response.status} for {url}"
                            )
                    if method != "token_refresh" and response.status == 401:
                        raise _TokenRejected()
                    if (
                        method == "get"
                        and _retry
                        and response.status in SUSPECT_TOKEN_STATUSES
                    ):
                        # If NPM won't refresh the token either, log in again.
                        # The old token is only replaced once that succeeds, so
                        # an outage can't force a 2FA user to re-authenticate.
                        if not await self.async_refresh_token():
                            await self.async_get_new_token()
                        return await self.api_wrapper(method, url, _retry=False)
                    return await response.json()

                elif method == "put":
                    response = await self._session.put(url, headers=headers, json=data)
                    if response.status == 401:
                        raise _TokenRejected()
                    return await response.json()

                elif method == "patch":
                    response = await self._session.patch(
                        url, headers=headers, json=data
                    )
                    if response.status == 401:
                        raise _TokenRejected()

                elif method == "post" or method == "token":
                    kwargs = {}
                    if timeout is not None:
                        # The session has its own limit of 5 minutes. An NPM
                        # that is down must still be noticed quickly.
                        kwargs["timeout"] = aiohttp.ClientTimeout(
                            total=timeout, sock_connect=TIMEOUT
                        )
                    response = await self._session.post(
                        url, headers=headers, json=data, **kwargs
                    )
                    if method != "token" and response.status == 401:
                        raise _TokenRejected()
                    if method == "token" and (
                        response.status == 429 or response.status >= 500
                    ):
                        # Server trouble or rate limiting, not bad credentials.
                        raise NpmSwitchesConnectionError(
                            f"NPM returned HTTP {response.status} for {url}"
                        )
                    return await response.json()

        except _TokenRejected:
            self._token = None
            self._headers = None
            if not _retry:
                raise NpmSwitchesAuthError("NPM rejected token (HTTP 401)")
            # Try one silent re-login. Raises NpmSwitchesAuthError (including the
            # 2FA-required subclass) if interactive re-authentication is needed.
            await self.async_get_new_token()
            return await self.api_wrapper(
                method, url, data=data, headers=None, _retry=False, timeout=timeout
            )

        except TimeoutError as exception:
            raise NpmSwitchesConnectionError(
                f"Timeout waiting for NPM at {url}"
            ) from exception
        except aiohttp.ContentTypeError as exception:
            # A ClientError, but NPM or a proxy did answer, typically with HTML.
            raise NpmSwitchesConnectionError(
                f"NPM sent an unreadable answer for {url} (HTTP {exception.status})"
            ) from exception
        except (aiohttp.ClientError, OSError) as exception:
            raise NpmSwitchesConnectionError(
                f"Could not reach NPM at {url}: {exception}"
            ) from exception
        except (KeyError, TypeError, ValueError) as exception:
            raise NpmSwitchesConnectionError(
                f"NPM sent an unreadable answer for {url}"
            ) from exception
