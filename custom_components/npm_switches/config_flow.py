"""Adds config flow for Blueprint."""

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.util import slugify
import voluptuous as vol

from .api import (
    NpmSwitchesApiClient,
    NpmSwitchesConnectionError,
    NpmSwitchesInvalidTwoFactorError,
    NpmSwitchesTwoFactorRequiredError,
)
from .const import (
    CONF_NPM_URL,
    CONF_PASSWORD,
    CONF_TFA_CODE,
    CONF_TOKEN,
    CONF_TOKEN_EXPIRES,
    CONF_USERNAME,
    DOMAIN,
    CONF_INDLUDE_PROXY,
    CONF_INCLUDE_REDIR,
    CONF_INCLUDE_STREAMS,
    CONF_INCLUDE_DEAD,
    CONF_INCLUDE_SENSORS,
    CONF_INCLUDE_CERTS,
    CONF_INCLUDE_ACCESS_LISTS,
    CONF_AUTO_ADD_HOSTS,
    DEFAULT_USERNAME,
    DEFAULT_PASSWORD,
    DEFAULT_NPM_URL,
    DEFAULT_INDLUDE_PROXY,
    DEFAULT_INCLUDE_REDIR,
    DEFAULT_INCLUDE_STREAMS,
    DEFAULT_INCLUDE_DEAD,
    DEFAULT_INCLUDE_SENSORS,
    DEFAULT_INCLUDE_CERTS,
    DEFAULT_INCLUDE_ACCESS_LISTS,
    DEFAULT_AUTO_ADD_HOSTS,
)


DOCS_URL = "https://github.com/InTheDaylight14/nginx-proxy-manager-switches"


class NPMSwitchesFloHandler(config_entries.ConfigFlow, domain=DOMAIN):
    """Config flow for NPM Switches."""

    VERSION = 1

    def __init__(self):
        """Initialize."""
        self._errors = {}
        self.clean_npm_url = None
        self._user_input = None
        self._challenge_token = None
        self._reauth_entry = None
        self._reconfigure_entry = None

    async def async_step_user(self, user_input=None):
        """Handle a flow initialized by the user."""
        self._errors = {}

        if user_input is not None:
            user_input[CONF_NPM_URL] = user_input[CONF_NPM_URL].strip().rstrip("/")
            scheme_end = user_input[CONF_NPM_URL].find("://") + 3
            self.clean_npm_url = user_input[CONF_NPM_URL][scheme_end:]
            user_input["clean_npm_url"] = slugify(f"{self.clean_npm_url}")

            existing_entry = self._async_entry_for_username(self.clean_npm_url)
            if existing_entry:
                return self.async_abort(reason="already_configured")

            session = async_create_clientsession(self.hass)
            client = NpmSwitchesApiClient(
                user_input[CONF_USERNAME],
                user_input[CONF_PASSWORD],
                user_input[CONF_NPM_URL],
                session,
            )
            try:
                await client.async_get_new_token()
            except NpmSwitchesTwoFactorRequiredError as err:
                self._user_input = dict(user_input)
                self._challenge_token = err.challenge_token
                return await self.async_step_tfa()
            except NpmSwitchesConnectionError:
                self._errors["base"] = "cannot_connect"
                return await self._show_config_form(user_input)
            except Exception:  # pylint: disable=broad-except
                self._errors["base"] = "auth"
                return await self._show_config_form(user_input)

            data = dict(user_input)
            data[CONF_TOKEN] = client.token
            data[CONF_TOKEN_EXPIRES] = client.token_expires_iso
            return self.async_create_entry(title=self.clean_npm_url, data=data)

        return await self._show_config_form()

    async def async_step_tfa(self, user_input=None):
        """Handle second-step 2FA verification code."""
        self._errors = {}

        if user_input is not None:
            session = async_create_clientsession(self.hass)
            client = NpmSwitchesApiClient(
                self._user_input[CONF_USERNAME],
                self._user_input[CONF_PASSWORD],
                self._user_input[CONF_NPM_URL],
                session,
            )
            try:
                await client.async_verify_2fa(
                    self._challenge_token, user_input[CONF_TFA_CODE]
                )
            except NpmSwitchesInvalidTwoFactorError:
                self._errors["base"] = "invalid_tfa"
            except Exception:  # pylint: disable=broad-except
                self._errors["base"] = "auth"
            else:
                data = dict(self._user_input)
                data[CONF_TOKEN] = client.token
                data[CONF_TOKEN_EXPIRES] = client.token_expires_iso
                if self._reauth_entry is not None:
                    self.hass.config_entries.async_update_entry(
                        self._reauth_entry, data=data
                    )
                    await self.hass.config_entries.async_reload(
                        self._reauth_entry.entry_id
                    )
                    return self.async_abort(reason="reauth_successful")
                if self._reconfigure_entry is not None:
                    return await self._async_finish_reconfigure(data)
                return self.async_create_entry(title=self.clean_npm_url, data=data)

        return self.async_show_form(
            step_id="tfa",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_TFA_CODE): selector.TextSelector(
                        selector.TextSelectorConfig(
                            type=selector.TextSelectorType.TEXT,
                            autocomplete="one-time-code",
                        )
                    ),
                }
            ),
            errors=self._errors,
        )

    async def async_step_reauth(self, entry_data):  # pylint: disable=unused-argument
        """Handle re-authentication when the NPM JWT expires."""
        self._reauth_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"]
        )
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        """Confirm credentials and trigger 2FA if enabled during reauth."""
        self._errors = {}
        assert self._reauth_entry is not None

        if user_input is not None:
            merged_data = {
                **self._reauth_entry.data,
                CONF_USERNAME: user_input[CONF_USERNAME],
                CONF_PASSWORD: user_input[CONF_PASSWORD],
            }
            session = async_create_clientsession(self.hass)
            client = NpmSwitchesApiClient(
                merged_data[CONF_USERNAME],
                merged_data[CONF_PASSWORD],
                merged_data[CONF_NPM_URL],
                session,
            )
            try:
                await client.async_get_new_token()
            except NpmSwitchesTwoFactorRequiredError as err:
                self._user_input = merged_data
                self._challenge_token = err.challenge_token
                return await self.async_step_tfa()
            except NpmSwitchesConnectionError:
                self._errors["base"] = "cannot_connect"
            except Exception:  # pylint: disable=broad-except
                self._errors["base"] = "auth"
            else:
                merged_data[CONF_TOKEN] = client.token
                merged_data[CONF_TOKEN_EXPIRES] = client.token_expires_iso
                self.hass.config_entries.async_update_entry(
                    self._reauth_entry, data=merged_data
                )
                await self.hass.config_entries.async_reload(self._reauth_entry.entry_id)
                return self.async_abort(reason="reauth_successful")

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_USERNAME,
                        default=self._reauth_entry.data.get(
                            CONF_USERNAME, DEFAULT_USERNAME
                        ),
                    ): str,
                    vol.Required(CONF_PASSWORD): selector.TextSelector(
                        selector.TextSelectorConfig(
                            type=selector.TextSelectorType.PASSWORD
                        )
                    ),
                }
            ),
            errors=self._errors,
        )

    async def async_step_reconfigure(self, user_input=None):
        """Let the user change the NPM URL, username or password.

        The entry (and so every unique id and entity) is kept; only its data
        and title are updated, then the entry is reloaded.
        """
        self._errors = {}
        self._reconfigure_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"]
        )
        entry = self._reconfigure_entry

        if user_input is not None:
            npm_url = user_input[CONF_NPM_URL].strip().rstrip("/")
            scheme_end = npm_url.find("://") + 3
            self.clean_npm_url = npm_url[scheme_end:]

            other_entry = self._async_entry_for_username(self.clean_npm_url)
            if other_entry is not None and other_entry.entry_id != entry.entry_id:
                return self.async_abort(reason="already_configured")

            # A blank password keeps the stored one.
            merged_data = {
                **entry.data,
                CONF_NPM_URL: npm_url,
                CONF_USERNAME: user_input[CONF_USERNAME],
                CONF_PASSWORD: user_input.get(CONF_PASSWORD)
                or entry.data.get(CONF_PASSWORD),
                "clean_npm_url": slugify(self.clean_npm_url),
            }
            client = NpmSwitchesApiClient(
                merged_data[CONF_USERNAME],
                merged_data[CONF_PASSWORD],
                merged_data[CONF_NPM_URL],
                async_create_clientsession(self.hass),
            )
            try:
                await client.async_get_new_token()
            except NpmSwitchesTwoFactorRequiredError as err:
                self._user_input = merged_data
                self._challenge_token = err.challenge_token
                return await self.async_step_tfa()
            except NpmSwitchesConnectionError:
                self._errors["base"] = "cannot_connect"
            except Exception:  # pylint: disable=broad-except
                self._errors["base"] = "auth"
            else:
                merged_data[CONF_TOKEN] = client.token
                merged_data[CONF_TOKEN_EXPIRES] = client.token_expires_iso
                return await self._async_finish_reconfigure(merged_data)

        defaults = user_input or entry.data
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_NPM_URL, default=defaults.get(CONF_NPM_URL, DEFAULT_NPM_URL)
                    ): str,
                    vol.Required(
                        CONF_USERNAME,
                        default=defaults.get(CONF_USERNAME, DEFAULT_USERNAME),
                    ): str,
                    vol.Optional(CONF_PASSWORD): selector.TextSelector(
                        selector.TextSelectorConfig(
                            type=selector.TextSelectorType.PASSWORD
                        )
                    ),
                }
            ),
            errors=self._errors,
        )

    async def _async_finish_reconfigure(self, data):
        """Store the new connection details and reload the entry."""
        entry = self._reconfigure_entry
        self.hass.config_entries.async_update_entry(
            entry, title=self.clean_npm_url, data=data
        )
        await self.hass.config_entries.async_reload(entry.entry_id)
        return self.async_abort(reason="reconfigure_successful")

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return NPMSwitchesOptionsFlowHandler()

    async def _show_config_form(self, user_input=None):
        """Show the configuration form to edit location data."""
        defaults = user_input or {}
        username_key = (
            vol.Required(CONF_USERNAME, default=defaults[CONF_USERNAME])
            if defaults.get(CONF_USERNAME)
            else vol.Required(CONF_USERNAME)
        )
        password_key = (
            vol.Required(CONF_PASSWORD, default=defaults[CONF_PASSWORD])
            if defaults.get(CONF_PASSWORD)
            else vol.Required(CONF_PASSWORD)
        )
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    username_key: str,
                    password_key: selector.TextSelector(
                        selector.TextSelectorConfig(
                            type=selector.TextSelectorType.PASSWORD
                        )
                    ),
                    vol.Required(
                        CONF_NPM_URL,
                        default=defaults.get(CONF_NPM_URL, DEFAULT_NPM_URL),
                    ): str,
                    vol.Optional(
                        CONF_INCLUDE_SENSORS,
                        default=defaults.get(
                            CONF_INCLUDE_SENSORS, DEFAULT_INCLUDE_SENSORS
                        ),
                    ): bool,
                    vol.Optional(
                        CONF_INDLUDE_PROXY,
                        default=defaults.get(CONF_INDLUDE_PROXY, DEFAULT_INDLUDE_PROXY),
                    ): bool,
                    vol.Optional(
                        CONF_INCLUDE_REDIR,
                        default=defaults.get(CONF_INCLUDE_REDIR, DEFAULT_INCLUDE_REDIR),
                    ): bool,
                    vol.Optional(
                        CONF_INCLUDE_STREAMS,
                        default=defaults.get(
                            CONF_INCLUDE_STREAMS, DEFAULT_INCLUDE_STREAMS
                        ),
                    ): bool,
                    vol.Optional(
                        CONF_INCLUDE_DEAD,
                        default=defaults.get(CONF_INCLUDE_DEAD, DEFAULT_INCLUDE_DEAD),
                    ): bool,
                    vol.Optional(
                        CONF_INCLUDE_CERTS,
                        default=defaults.get(CONF_INCLUDE_CERTS, DEFAULT_INCLUDE_CERTS),
                    ): bool,
                    vol.Optional(
                        CONF_INCLUDE_ACCESS_LISTS,
                        default=defaults.get(
                            CONF_INCLUDE_ACCESS_LISTS, DEFAULT_INCLUDE_ACCESS_LISTS
                        ),
                    ): bool,
                    vol.Optional(
                        CONF_AUTO_ADD_HOSTS,
                        default=defaults.get(
                            CONF_AUTO_ADD_HOSTS, DEFAULT_AUTO_ADD_HOSTS
                        ),
                    ): bool,
                }
            ),
            errors=self._errors,
            description_placeholders={"docs_url": DOCS_URL},
        )

    @callback
    def _async_entry_for_username(self, username):
        """Find an existing entry for a username."""
        for entry in self._async_current_entries():
            # if entry.data.get(CONF_NPM_URL) == username:
            if entry.title == username:
                return entry
        return None


class NPMSwitchesOptionsFlowHandler(config_entries.OptionsFlow):
    """NPM Switches config flow options handler."""

    async def async_step_init(self, user_input=None):
        """Manage the options."""
        return await self.async_step_user(user_input)

    async def async_step_user(self, user_input=None):
        """Handle a flow initialized by the user."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_INDLUDE_PROXY,
                        default=self.config_entry.options.get(
                            CONF_INDLUDE_PROXY,
                            self.config_entry.data.get(
                                CONF_INDLUDE_PROXY, DEFAULT_INDLUDE_PROXY
                            ),
                        ),
                    ): bool,
                    vol.Optional(
                        CONF_INCLUDE_REDIR,
                        default=self.config_entry.options.get(
                            CONF_INCLUDE_REDIR,
                            self.config_entry.data.get(
                                CONF_INCLUDE_REDIR, DEFAULT_INCLUDE_REDIR
                            ),
                        ),
                    ): bool,
                    vol.Optional(
                        CONF_INCLUDE_STREAMS,
                        default=self.config_entry.options.get(
                            CONF_INCLUDE_STREAMS,
                            self.config_entry.data.get(
                                CONF_INCLUDE_STREAMS, DEFAULT_INCLUDE_STREAMS
                            ),
                        ),
                    ): bool,
                    vol.Optional(
                        CONF_INCLUDE_DEAD,
                        default=self.config_entry.options.get(
                            CONF_INCLUDE_DEAD,
                            self.config_entry.data.get(
                                CONF_INCLUDE_DEAD, DEFAULT_INCLUDE_DEAD
                            ),
                        ),
                    ): bool,
                    vol.Optional(
                        CONF_INCLUDE_SENSORS,
                        default=self.config_entry.options.get(
                            CONF_INCLUDE_SENSORS,
                            self.config_entry.data.get(
                                CONF_INCLUDE_SENSORS, DEFAULT_INCLUDE_SENSORS
                            ),
                        ),
                    ): bool,
                    vol.Optional(
                        CONF_INCLUDE_CERTS,
                        default=self.config_entry.options.get(
                            CONF_INCLUDE_CERTS,
                            self.config_entry.data.get(
                                CONF_INCLUDE_CERTS, DEFAULT_INCLUDE_CERTS
                            ),
                        ),
                    ): bool,
                    vol.Optional(
                        CONF_INCLUDE_ACCESS_LISTS,
                        default=self.config_entry.options.get(
                            CONF_INCLUDE_ACCESS_LISTS,
                            self.config_entry.data.get(
                                CONF_INCLUDE_ACCESS_LISTS, DEFAULT_INCLUDE_ACCESS_LISTS
                            ),
                        ),
                    ): bool,
                    vol.Optional(
                        CONF_AUTO_ADD_HOSTS,
                        default=self.config_entry.options.get(
                            CONF_AUTO_ADD_HOSTS,
                            self.config_entry.data.get(
                                CONF_AUTO_ADD_HOSTS, DEFAULT_AUTO_ADD_HOSTS
                            ),
                        ),
                    ): bool,
                }
            ),
        )
