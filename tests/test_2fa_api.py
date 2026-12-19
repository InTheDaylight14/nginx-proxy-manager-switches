"""Unit tests for 2-step 2FA authentication, persisted JWT refresh, and 401 handling."""

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import sys
import types
import unittest

_ROOT = Path(__file__).resolve().parents[1]
_PKG_DIR = _ROOT / "custom_components" / "npm_switches"


def _load_api_module():
    """Load custom_components.npm_switches.api with lightweight stubs if needed."""
    try:
        # With Home Assistant installed, reuse the real module. Re-executing
        # api.py would replace it in sys.modules and give later tests a second
        # copy of its classes/exceptions that no longer match.
        import homeassistant.util.dt  # noqa: F401
        from custom_components.npm_switches import api as real_api

        return real_api
    except ImportError:
        pass

    try:
        import homeassistant.util.dt  # noqa: F401
    except ImportError:
        ha_mod = types.ModuleType("homeassistant")
        ha_util = types.ModuleType("homeassistant.util")
        ha_dt = types.ModuleType("homeassistant.util.dt")
        ha_dt.utcnow = lambda: datetime.now(timezone.utc)
        ha_dt.parse_datetime = lambda s: datetime.fromisoformat(
            s.replace("Z", "+00:00")
        )
        ha_util.dt = ha_dt
        ha_mod.util = ha_util
        sys.modules["homeassistant"] = ha_mod
        sys.modules["homeassistant.util"] = ha_util
        sys.modules["homeassistant.util.dt"] = ha_dt

    try:
        import aiohttp  # noqa: F401
    except ImportError:
        aiohttp_mod = types.ModuleType("aiohttp")

        class _ClientError(Exception):
            pass

        class _ClientSession:
            pass

        aiohttp_mod.ClientError = _ClientError
        aiohttp_mod.ClientSession = _ClientSession
        sys.modules["aiohttp"] = aiohttp_mod

    try:
        import async_timeout  # noqa: F401
    except ImportError:
        at_mod = types.ModuleType("async_timeout")

        @asynccontextmanager
        async def _timeout(_seconds):
            yield

        at_mod.timeout = _timeout
        sys.modules["async_timeout"] = at_mod

    for mod_name, mod_path in (
        ("custom_components", _ROOT / "custom_components"),
        ("custom_components.npm_switches", _PKG_DIR),
    ):
        if mod_name not in sys.modules:
            pkg = types.ModuleType(mod_name)
            pkg.__path__ = [str(mod_path)]
            sys.modules[mod_name] = pkg

    api_spec = importlib.util.spec_from_file_location(
        "custom_components.npm_switches.api", _PKG_DIR / "api.py"
    )
    api_mod = importlib.util.module_from_spec(api_spec)
    sys.modules["custom_components.npm_switches.api"] = api_mod
    api_spec.loader.exec_module(api_mod)
    return api_mod


api_mod = _load_api_module()


class _FakeResponse:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status = status

    async def json(self):
        return self._payload


class _FakeSession:
    def __init__(self, post_responses=None, get_responses=None):
        self.post_responses = list(post_responses or [])
        self.get_responses = list(get_responses or [])
        self.calls = []

    async def post(self, url, headers=None, json=None):
        self.calls.append(("POST", url, headers, json))
        resp = self.post_responses.pop(0)
        if isinstance(resp, BaseException):
            raise resp
        if isinstance(resp, _FakeResponse):
            return resp
        return _FakeResponse(resp)

    async def get(self, url, headers=None):
        self.calls.append(("GET", url, headers, None))
        resp = self.get_responses.pop(0)
        if isinstance(resp, _FakeResponse):
            return resp
        return _FakeResponse(resp)


def _iso_in(hours: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()


class TestNpm2FAApiClient(unittest.IsolatedAsyncioTestCase):
    """Test 2-step 2FA login, persisted JWT refresh, and 401 reauth triggers."""

    NPM_URL = "http://127.0.0.1:81"

    async def test_standard_login_without_2fa_fires_callback(self):
        updates = []
        exp = _iso_in(24)
        session = _FakeSession(post_responses=[{"token": "jwt-plain", "expires": exp}])
        client = api_mod.NpmSwitchesApiClient(
            "admin@example.com",
            "pw",
            self.NPM_URL,
            session,
            on_token_update=lambda t, e: updates.append((t, e)),
        )
        await client.async_get_new_token()
        self.assertEqual(client.token, "jwt-plain")
        self.assertEqual(client.token_expires_iso, exp)
        self.assertEqual(updates, [("jwt-plain", exp)])

    async def test_2fa_challenge_and_verify_succeeds(self):
        updates = []
        exp = _iso_in(24)
        session = _FakeSession(
            post_responses=[
                {"requires_2fa": True, "challenge_token": "chal-123"},
                {"token": "jwt-2fa", "expires": exp},
            ]
        )
        client = api_mod.NpmSwitchesApiClient(
            "admin@example.com",
            "pw",
            self.NPM_URL,
            session,
            on_token_update=lambda t, e: updates.append((t, e)),
        )
        with self.assertRaises(api_mod.NpmSwitchesTwoFactorRequiredError) as ctx:
            await client.async_get_new_token()
        self.assertEqual(ctx.exception.challenge_token, "chal-123")

        await client.async_verify_2fa(ctx.exception.challenge_token, " 123456 ")
        self.assertEqual(client.token, "jwt-2fa")
        self.assertEqual(updates, [("jwt-2fa", exp)])
        self.assertEqual(session.calls[1][1], f"{self.NPM_URL}/api/tokens/2fa")
        self.assertEqual(
            session.calls[1][3],
            {"challenge_token": "chal-123", "code": "123456"},
        )

    async def test_invalid_2fa_code_raises(self):
        session = _FakeSession(
            post_responses=[
                {"error": {"code": 401, "message": "Invalid verification code"}}
            ]
        )
        client = api_mod.NpmSwitchesApiClient(
            "admin@example.com", "pw", self.NPM_URL, session
        )
        with self.assertRaises(api_mod.NpmSwitchesInvalidTwoFactorError):
            await client.async_verify_2fa("chal-123", "000000")

    async def test_persisted_token_above_12h_skips_network_auth(self):
        session = _FakeSession()
        exp = _iso_in(20)
        client = api_mod.NpmSwitchesApiClient(
            "admin@example.com",
            "pw",
            self.NPM_URL,
            session,
            token="jwt-persisted",
            token_expires=exp,
        )
        await client.async_check_token_expiration()
        self.assertEqual(client.token, "jwt-persisted")
        self.assertEqual(session.calls, [])

    async def test_proactive_refresh_within_12h_avoids_2fa(self):
        updates = []
        new_exp = _iso_in(24)
        session = _FakeSession(
            get_responses=[{"token": "jwt-refreshed", "expires": new_exp}]
        )
        client = api_mod.NpmSwitchesApiClient(
            "admin@example.com",
            "pw",
            self.NPM_URL,
            session,
            token="jwt-old",
            token_expires=_iso_in(6),
            on_token_update=lambda t, e: updates.append((t, e)),
        )
        await client.async_check_token_expiration()
        self.assertEqual(client.token, "jwt-refreshed")
        self.assertEqual(updates, [("jwt-refreshed", new_exp)])
        self.assertEqual(len(session.calls), 1)
        self.assertEqual(session.calls[0][0], "GET")
        self.assertEqual(session.calls[0][1], f"{self.NPM_URL}/api/tokens")

    async def test_refresh_failure_keeps_still_valid_token(self):
        """A failed refresh must not force a 2FA login while the token is valid."""
        session = _FakeSession(
            get_responses=[{"error": {"code": 401, "message": "Token expired"}}],
        )
        client = api_mod.NpmSwitchesApiClient(
            "admin@example.com",
            "pw",
            self.NPM_URL,
            session,
            token="jwt-old",
            token_expires=_iso_in(6),
        )
        await client.async_check_token_expiration()
        self.assertEqual(client.token, "jwt-old")
        self.assertEqual(len(session.calls), 1)

    async def test_expired_token_on_2fa_account_raises_tfa_required(self):
        session = _FakeSession(
            post_responses=[{"requires_2fa": True, "challenge_token": "chal-expired"}]
        )
        client = api_mod.NpmSwitchesApiClient(
            "admin@example.com",
            "pw",
            self.NPM_URL,
            session,
            token="jwt-expired",
            token_expires=_iso_in(-2),
        )
        with self.assertRaises(api_mod.NpmSwitchesTwoFactorRequiredError):
            await client.async_check_token_expiration()

    async def test_http_401_silently_relogs_in_without_2fa(self):
        new_exp = _iso_in(24)
        session = _FakeSession(
            get_responses=[
                _FakeResponse({"error": {"message": "Unauthorized"}}, status=401),
                [{"id": 1, "enabled": 1}],
            ],
            post_responses=[{"token": "jwt-new", "expires": new_exp}],
        )
        client = api_mod.NpmSwitchesApiClient(
            "admin@example.com",
            "pw",
            self.NPM_URL,
            session,
            token="jwt-revoked",
            token_expires=_iso_in(20),
        )
        hosts = await client.get_proxy_hosts()
        self.assertIn("1", hosts)
        self.assertEqual(client.token, "jwt-new")
        self.assertEqual(session.calls[-1][2], {"Authorization": "Bearer jwt-new"})

    async def test_http_401_on_2fa_account_raises_tfa_required(self):
        session = _FakeSession(
            get_responses=[
                _FakeResponse({"error": {"message": "Unauthorized"}}, status=401)
            ],
            post_responses=[{"requires_2fa": True, "challenge_token": "chal"}],
        )
        client = api_mod.NpmSwitchesApiClient(
            "admin@example.com",
            "pw",
            self.NPM_URL,
            session,
            token="jwt-valid",
            token_expires=_iso_in(20),
        )
        with self.assertRaises(api_mod.NpmSwitchesTwoFactorRequiredError):
            await client.get_proxy_hosts()
        self.assertIsNone(client.token)

    async def test_repeated_401_after_relogin_raises_auth_error(self):
        session = _FakeSession(
            get_responses=[
                _FakeResponse({"error": {"message": "Unauthorized"}}, status=401),
                _FakeResponse({"error": {"message": "Unauthorized"}}, status=401),
            ],
            post_responses=[{"token": "jwt-new", "expires": _iso_in(24)}],
        )
        client = api_mod.NpmSwitchesApiClient(
            "admin@example.com",
            "pw",
            self.NPM_URL,
            session,
            token="jwt-valid",
            token_expires=_iso_in(20),
        )
        with self.assertRaises(api_mod.NpmSwitchesAuthError):
            await client.get_proxy_hosts()
        self.assertIsNone(client.token)

    async def test_naive_expiry_is_treated_as_utc(self):
        naive = (datetime.now(timezone.utc) + timedelta(hours=20)).replace(
            tzinfo=None
        )
        session = _FakeSession()
        client = api_mod.NpmSwitchesApiClient(
            "admin@example.com",
            "pw",
            self.NPM_URL,
            session,
            token="jwt-persisted",
            token_expires=naive.isoformat(),
        )
        await client.async_check_token_expiration()
        self.assertEqual(client.token, "jwt-persisted")

    async def test_unreachable_url_raises_connection_error(self):
        session = _FakeSession(
            post_responses=[sys.modules["aiohttp"].ClientError("Domain name not found")]
        )
        client = api_mod.NpmSwitchesApiClient(
            "admin@example.com", "pw", "http://beebuntu:81", session
        )
        with self.assertRaises(api_mod.NpmSwitchesConnectionError):
            await client.async_get_new_token()


if __name__ == "__main__":
    unittest.main()
