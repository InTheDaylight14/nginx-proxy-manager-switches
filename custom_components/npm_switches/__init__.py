"""
Custom integration to integrate npm_switches with Home Assistant.

For more details about this integration, please refer to
https://github.com/InTheDaylight14/nginx-proxy-manager-switches
"""

import asyncio
from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.typing import ConfigType
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .migration import async_migrate_unique_ids
from .api import NpmSwitchesApiClient, NpmSwitchesAuthError

from .const import (
    CONF_NPM_URL,
    CONF_PASSWORD,
    CONF_TOKEN,
    CONF_TOKEN_EXPIRES,
    CONF_USERNAME,
    DOMAIN,
    PLATFORMS,
    STARTUP_MESSAGE,
    CONF_INDLUDE_PROXY,
    CONF_INCLUDE_REDIR,
    CONF_INCLUDE_STREAMS,
    CONF_INCLUDE_DEAD,
    CONF_INCLUDE_CERTS,
    CONF_INCLUDE_ACCESS_LISTS,
    DEFAULT_INDLUDE_PROXY,
    DEFAULT_INCLUDE_REDIR,
    DEFAULT_INCLUDE_STREAMS,
    DEFAULT_INCLUDE_DEAD,
    DEFAULT_INCLUDE_CERTS,
    DEFAULT_INCLUDE_ACCESS_LISTS,
)

SCAN_INTERVAL = timedelta(seconds=60)

_LOGGER: logging.Logger = logging.getLogger(__package__)


async def async_setup(hass: HomeAssistant, config: ConfigType):
    """Set up this integration using YAML is not supported."""
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Set up this integration using UI."""
    if hass.data.get(DOMAIN) is None:
        hass.data.setdefault(DOMAIN, {})
        _LOGGER.info(STARTUP_MESSAGE)

    username = entry.data.get(CONF_USERNAME)
    password = entry.data.get(CONF_PASSWORD)
    npm_url = entry.data.get(CONF_NPM_URL)
    token = entry.data.get(CONF_TOKEN)
    token_expires = entry.data.get(CONF_TOKEN_EXPIRES)

    session = async_get_clientsession(hass)
    client = NpmSwitchesApiClient(
        username,
        password,
        npm_url,
        session,
        token=token,
        token_expires=token_expires,
    )

    coordinator = NpmSwitchesUpdateCoordinator(hass, client=client, entry=entry)

    def _persist_token(new_token: str, new_expires: str) -> None:
        """Persist refreshed JWT without triggering a full entry reload."""
        hass.config_entries.async_update_entry(
            entry,
            data={
                **entry.data,
                CONF_TOKEN: new_token,
                CONF_TOKEN_EXPIRES: new_expires,
            },
        )

    client._on_token_update = _persist_token

    await coordinator.async_config_entry_first_refresh()

    hass.data[DOMAIN][entry.entry_id] = coordinator

    async_migrate_unique_ids(hass, entry, client)

    for platform in PLATFORMS:
        if entry.options.get(platform, True):
            coordinator.platforms.append(platform)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    return True


class NpmSwitchesUpdateCoordinator(DataUpdateCoordinator):
    """Class to manage fetching data from the API."""

    def __init__(
        self, hass: HomeAssistant, client: NpmSwitchesApiClient, entry: ConfigEntry
    ) -> None:
        """Initialize."""
        self.api = client
        self.platforms = []
        self.entry = entry
        # Reloads are only needed when options change; token persistence and
        # reauth (which reloads explicitly) only touch entry.data.
        self.options_snapshot = dict(entry.options)

        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=SCAN_INTERVAL)

    async def _async_update_data(self):
        """Update data via library."""
        include_proxy = self.entry.options.get(
            CONF_INDLUDE_PROXY,
            self.entry.data.get(CONF_INDLUDE_PROXY, DEFAULT_INDLUDE_PROXY),
        )
        include_redir = self.entry.options.get(
            CONF_INCLUDE_REDIR,
            self.entry.data.get(CONF_INCLUDE_REDIR, DEFAULT_INCLUDE_REDIR),
        )
        include_streams = self.entry.options.get(
            CONF_INCLUDE_STREAMS,
            self.entry.data.get(CONF_INCLUDE_STREAMS, DEFAULT_INCLUDE_STREAMS),
        )
        include_dead = self.entry.options.get(
            CONF_INCLUDE_DEAD,
            self.entry.data.get(CONF_INCLUDE_DEAD, DEFAULT_INCLUDE_DEAD),
        )
        include_certs = self.entry.options.get(
            CONF_INCLUDE_CERTS,
            self.entry.data.get(CONF_INCLUDE_CERTS, DEFAULT_INCLUDE_CERTS),
        )
        include_access_lists = self.entry.options.get(
            CONF_INCLUDE_ACCESS_LISTS,
            self.entry.data.get(
                CONF_INCLUDE_ACCESS_LISTS, DEFAULT_INCLUDE_ACCESS_LISTS
            ),
        )

        if include_proxy or include_access_lists:
            try:
                await self.api.get_proxy_hosts()
            except NpmSwitchesAuthError as exception:
                raise ConfigEntryAuthFailed(str(exception)) from exception
            except Exception as exception:
                raise UpdateFailed(f"Error communicating with NPM: {exception}") from exception

        if include_redir:
            try:
                await self.api.get_redirection_hosts()
            except NpmSwitchesAuthError as exception:
                raise ConfigEntryAuthFailed(str(exception)) from exception
            except Exception as exception:
                raise UpdateFailed(f"Error communicating with NPM: {exception}") from exception

        if include_streams:
            try:
                await self.api.get_stream_hosts()
            except NpmSwitchesAuthError as exception:
                raise ConfigEntryAuthFailed(str(exception)) from exception
            except Exception as exception:
                raise UpdateFailed(f"Error communicating with NPM: {exception}") from exception

        if include_dead:
            try:
                await self.api.get_dead_hosts()
            except NpmSwitchesAuthError as exception:
                raise ConfigEntryAuthFailed(str(exception)) from exception
            except Exception as exception:
                raise UpdateFailed(f"Error communicating with NPM: {exception}") from exception

        if include_certs:
            try:
                await self.api.get_certificates()
            except NpmSwitchesAuthError as exception:
                raise ConfigEntryAuthFailed(str(exception)) from exception
            except Exception as exception:
                raise UpdateFailed(f"Error communicating with NPM: {exception}") from exception

        if include_access_lists:
            try:
                await self.api.get_access_lists()
            except NpmSwitchesAuthError as exception:
                raise ConfigEntryAuthFailed(str(exception)) from exception
            except Exception as exception:
                raise UpdateFailed(f"Error communicating with NPM: {exception}") from exception


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Handle removal of an entry."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    unloaded = all(
        await asyncio.gather(
            *[
                hass.config_entries.async_forward_entry_unload(entry, platform)
                for platform in PLATFORMS
                if platform in coordinator.platforms
            ]
        )
    )
    if unloaded:
        hass.data[DOMAIN].pop(entry.entry_id)

    return unloaded


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry."""
    coordinator = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if coordinator is not None and coordinator.options_snapshot == dict(entry.options):
        return
    # Go through HA so the entry's on_unload callbacks (entity listeners) run.
    await hass.config_entries.async_reload(entry.entry_id)
