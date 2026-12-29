"""Switch platform for npm_switches."""
import logging
from homeassistant.components.switch import SwitchEntity

# from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry

from .const import (
    DOMAIN,
    CONF_INDLUDE_PROXY,
    CONF_INCLUDE_REDIR,
    CONF_INCLUDE_STREAMS,
    CONF_INCLUDE_DEAD,
    DEFAULT_INDLUDE_PROXY,
    DEFAULT_INCLUDE_REDIR,
    DEFAULT_INCLUDE_STREAMS,
    DEFAULT_INCLUDE_DEAD,
)
from .entity import NpmSwitchesEntity, async_sync_entities, host_unique_id
from . import NpmSwitchesUpdateCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, entry, async_add_entities):
    """Setup switch platform."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    api = coordinator.api

    include_proxy = entry.options.get(
        CONF_INDLUDE_PROXY,
        entry.data.get(CONF_INDLUDE_PROXY, DEFAULT_INDLUDE_PROXY),
    )
    include_redir = entry.options.get(
        CONF_INCLUDE_REDIR,
        entry.data.get(CONF_INCLUDE_REDIR, DEFAULT_INCLUDE_REDIR),
    )
    include_streams = entry.options.get(
        CONF_INCLUDE_STREAMS,
        entry.data.get(CONF_INCLUDE_STREAMS, DEFAULT_INCLUDE_STREAMS),
    )
    include_dead = entry.options.get(
        CONF_INCLUDE_DEAD,
        entry.data.get(CONF_INCLUDE_DEAD, DEFAULT_INCLUDE_DEAD),
    )

    for include, host_type, attr, entity_class in (
        (include_proxy, "proxy-hosts", "proxy_hosts_data", NpmProxyBinarySwitch),
        (include_redir, "redirection-hosts", "redir_hosts_data", NpmRedirBinarySwitch),
        (include_streams, "streams", "stream_hosts_data", NpmStreamBinarySwitch),
        (include_dead, "dead-hosts", "dead_hosts_data", NpmDeadBinarySwitch),
    ):
        if include:
            async_sync_entities(
                coordinator,
                entry,
                async_add_entities,
                lambda attr=attr: getattr(api, attr),
                lambda host, cls=entity_class: cls(coordinator, entry, host),
                domain="switch",
                prefix=host_unique_id(entry.entry_id, host_type, ""),
            )


class NpmProxyBinarySwitch(NpmSwitchesEntity, SwitchEntity):
    """Switches to enable/disable the Proxy Host Type in NPM"""

    def __init__(
        self,
        coordinator: NpmSwitchesUpdateCoordinator,
        entry: ConfigEntry,
        host: dict,
    ) -> None:
        """Initialize proxy switch entity."""
        super().__init__(coordinator, entry)
        self.host = host
        self._attr_name = "Proxy " + self.host["domain_names"][0].replace(".", " ").capitalize()
        self.host_id = str(host["id"])
        self.host_type = "proxy-hosts"
        self._attr_unique_id = host_unique_id(entry.entry_id, self.host_type, self.host_id)

    async def async_turn_on(self, **kwargs):  # pylint: disable=unused-argument
        """Turn on the switch."""
        await self.coordinator.api.enable_host(self.host_id, self.host_type)
        self.async_write_ha_state()
        self.host = await self.coordinator.api.get_host(self.host_id, self.host_type)

    async def async_turn_off(self, **kwargs):  # pylint: disable=unused-argument
        """Turn off the switch."""
        await self.coordinator.api.disable_host(self.host_id, self.host_type)
        self.async_write_ha_state()
        self.host = await self.coordinator.api.get_host(self.host_id, self.host_type)

    # @property
    # def name(self):
    #     """Return the name of the switch."""
    #     return "NPM " + self.host["domain_names"][0].replace(".", " ").capitalize()

    @property
    def available(self):
        """Unavailable once the host has been deleted in NPM."""
        return super().available and self.coordinator.api.has_host(
            self.host_id, self.host_type
        )

    @property
    def icon(self):
        """Return the icon of this switch."""
        if self.coordinator.api.is_host_enabled(self.host_id, self.host_type):
            return "mdi:check-network"
        return "mdi:close-network"

    @property
    def is_on(self):
        """Return true if the switch is on."""
        return self.coordinator.api.is_host_enabled(self.host_id, self.host_type)

    @property
    def extra_state_attributes(self):
        """Return device state attributes."""
        return {
            "id": self.host["id"],
            "domain_names": self.host["domain_names"],
            "access_list_id": self.host.get("access_list_id"),
        }

class NpmRedirBinarySwitch(NpmSwitchesEntity, SwitchEntity):
    """Switches to enable/disable the Redir Host Type in NPM"""

    def __init__(
        self,
        coordinator: NpmSwitchesUpdateCoordinator,
        entry: ConfigEntry,
        host: dict,
    ) -> None:
        """Initialize redir switch entity."""
        super().__init__(coordinator, entry)
        self.host = host
        self._attr_name = "Redirect " + self.host["domain_names"][0].replace(".", " ").capitalize()
        self.host_type = "redirection-hosts"
        self.host_id = str(host["id"])
        self._attr_unique_id = host_unique_id(entry.entry_id, self.host_type, self.host_id)

    async def async_turn_on(self, **kwargs):  # pylint: disable=unused-argument
        """Turn on the switch."""
        await self.coordinator.api.enable_host(self.host_id, self.host_type)
        self.async_write_ha_state()
        self.host = await self.coordinator.api.get_host(self.host_id, self.host_type)

    async def async_turn_off(self, **kwargs):  # pylint: disable=unused-argument
        """Turn off the switch."""
        await self.coordinator.api.disable_host(self.host_id, self.host_type)
        self.async_write_ha_state()
        self.host = await self.coordinator.api.get_host(self.host_id, self.host_type)

    @property
    def available(self):
        """Unavailable once the host has been deleted in NPM."""
        return super().available and self.coordinator.api.has_host(
            self.host_id, self.host_type
        )

    @property
    def icon(self):
        """Return the icon of this switch."""
        if self.coordinator.api.is_host_enabled(self.host_id, self.host_type):
            return "mdi:check-network"
        return "mdi:close-network"

    @property
    def is_on(self):
        """Return true if the switch is on."""
        return self.coordinator.api.is_host_enabled(self.host_id, self.host_type)

    @property
    def extra_state_attributes(self):
        """Return device state attributes."""
        return {
            "id": self.host["id"],
            "domain_names": self.host["domain_names"],
            # "forward_domain_name": self.host["forward_domain_names"],
        }

class NpmStreamBinarySwitch(NpmSwitchesEntity, SwitchEntity):
    """Switches to enable/disable the Redir Host Type in NPM"""

    def __init__(
        self,
        coordinator: NpmSwitchesUpdateCoordinator,
        entry: ConfigEntry,
        host: dict,
    ) -> None:
        """Initialize steam switch entity."""
        super().__init__(coordinator, entry)
        self.host = host
        self._attr_name = "Stream " + str(self.host["incoming_port"])
        self.host_type = "streams"
        self.host_id = str(host["id"])
        self._attr_unique_id = host_unique_id(entry.entry_id, self.host_type, self.host_id)

    async def async_turn_on(self, **kwargs):  # pylint: disable=unused-argument
        """Turn on the switch."""
        await self.coordinator.api.enable_host(self.host_id, self.host_type)
        self.async_write_ha_state()
        self.host = await self.coordinator.api.get_host(self.host_id, self.host_type)

    async def async_turn_off(self, **kwargs):  # pylint: disable=unused-argument
        """Turn off the switch."""
        await self.coordinator.api.disable_host(self.host_id, self.host_type)
        self.async_write_ha_state()
        self.host = await self.coordinator.api.get_host(self.host_id, self.host_type)

    @property
    def available(self):
        """Unavailable once the host has been deleted in NPM."""
        return super().available and self.coordinator.api.has_host(
            self.host_id, self.host_type
        )

    @property
    def icon(self):
        """Return the icon of this switch."""
        if self.coordinator.api.is_host_enabled(self.host_id, self.host_type):
            return "mdi:check-network"
        return "mdi:close-network"

    @property
    def is_on(self):
        """Return true if the switch is on."""
        return self.coordinator.api.is_host_enabled(self.host_id, self.host_type)

    @property
    def extra_state_attributes(self):
        """Return device state attributes."""
        return {
            "id": self.host["id"],
            "forwarding_host": self.host["forwarding_host"],
            "forwarding_port": self.host["forwarding_port"],
            # "forward_domain_name": self.host["forward_domain_names"],
        }

class NpmDeadBinarySwitch(NpmSwitchesEntity, SwitchEntity):
    """Switches to enable/disable the Dead Host Type in NPM"""

    def __init__(
        self,
        coordinator: NpmSwitchesUpdateCoordinator,
        entry: ConfigEntry,
        host: dict,
    ) -> None:
        """Initialize redir switch entity."""
        super().__init__(coordinator, entry)
        self.host = host
        self._attr_name = "404 " + self.host["domain_names"][0].replace(".", " ").capitalize()
        self.host_type = "dead-hosts"
        self.host_id = str(host["id"])
        self._attr_unique_id = host_unique_id(entry.entry_id, self.host_type, self.host_id)

    async def async_turn_on(self, **kwargs):  # pylint: disable=unused-argument
        """Turn on the switch."""
        await self.coordinator.api.enable_host(self.host_id, self.host_type)
        self.async_write_ha_state()
        self.host = await self.coordinator.api.get_host(self.host_id, self.host_type)

    async def async_turn_off(self, **kwargs):  # pylint: disable=unused-argument
        """Turn off the switch."""
        await self.coordinator.api.disable_host(self.host_id, self.host_type)
        self.async_write_ha_state()
        self.host = await self.coordinator.api.get_host(self.host_id, self.host_type)

    @property
    def available(self):
        """Unavailable once the host has been deleted in NPM."""
        return super().available and self.coordinator.api.has_host(
            self.host_id, self.host_type
        )

    @property
    def icon(self):
        """Return the icon of this switch."""
        if self.coordinator.api.is_host_enabled(self.host_id, self.host_type):
            return "mdi:check-network"
        return "mdi:close-network"

    @property
    def is_on(self):
        """Return true if the switch is on."""
        return self.coordinator.api.is_host_enabled(self.host_id, self.host_type)

    @property
    def extra_state_attributes(self):
        """Return device state attributes."""
        return {
            "id": self.host["id"],
            "domain_names": self.host["domain_names"],
            # "forward_domain_name": self.host["forward_domain_names"],
        }