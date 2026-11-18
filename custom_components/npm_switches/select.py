"""Select platform for NPM Switches."""
import logging
from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.util import slugify

from .const import (
    DOMAIN,
    CONF_INCLUDE_ACCESS_LISTS,
    DEFAULT_INCLUDE_ACCESS_LISTS,
    DEFAULT_ACCESS_LIST_NAME,
)
from .entity import NpmSwitchesEntity
from . import NpmSwitchesUpdateCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, entry, async_add_entities):
    """Setup select platform."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    api = coordinator.api

    include_access_lists = entry.options.get(
        CONF_INCLUDE_ACCESS_LISTS,
        entry.data.get(CONF_INCLUDE_ACCESS_LISTS, DEFAULT_INCLUDE_ACCESS_LISTS),
    )

    if not include_access_lists:
        return

    proxy_hosts = await api.get_proxy_hosts()
    await api.get_access_lists()

    entities = []
    for proxy_host in proxy_hosts.values():
        entities.append(NpmProxyAccessListSelect(coordinator, entry, proxy_host))

    async_add_entities(entities, True)


class NpmProxyAccessListSelect(NpmSwitchesEntity, SelectEntity):
    """Select entity for Proxy Host Access List in NPM."""

    def __init__(
        self,
        coordinator: NpmSwitchesUpdateCoordinator,
        entry: ConfigEntry,
        host: dict,
    ) -> None:
        """Initialize proxy access list select entity."""
        super().__init__(coordinator, entry)
        self.host = host
        self.host_id = str(host["id"])
        self.name = "Proxy " + self.host["domain_names"][0].replace(".", " ").capitalize() + " Access List"
        self.entity_id = "select." + slugify(f"{entry.title} {self.name}")
        self._attr_unique_id = f"{entry.entry_id} {self.name}"
        self._attr_icon = "mdi:shield-lock"

    @property
    def options(self) -> list[str]:
        """Return the available access list names."""
        options = [DEFAULT_ACCESS_LIST_NAME]
        if self.coordinator.api.access_lists_data:
            for al in self.coordinator.api.access_lists_data.values():
                name = al.get("name")
                if name and name not in options:
                    options.append(name)
        curr = self.current_option
        if curr and curr not in options:
            options.append(curr)
        return options

    @property
    def current_option(self) -> str | None:
        """Return the current selected access list."""
        host = self.coordinator.api.proxy_hosts_data.get(self.host_id, self.host)
        access_list_id = host.get("access_list_id", 0) if host else 0
        if not access_list_id or access_list_id == 0:
            return DEFAULT_ACCESS_LIST_NAME
        if self.coordinator.api.access_lists_data:
            al = self.coordinator.api.access_lists_data.get(str(access_list_id))
            if al:
                return al.get("name")
        return f"Unknown ({access_list_id})"

    async def async_select_option(self, option: str) -> None:
        """Change the selected access list."""
        target_id = None
        if option == DEFAULT_ACCESS_LIST_NAME or option.lower() in ("public", "publicly accessible", "none"):
            target_id = 0
        else:
            if self.coordinator.api.access_lists_data:
                for al_id, al in self.coordinator.api.access_lists_data.items():
                    if al.get("name") == option:
                        target_id = int(al_id)
                        break

        if target_id is None:
            _LOGGER.error("Access list '%s' not found for proxy host %s", option, self.host_id)
            return

        updated_host = await self.coordinator.api.set_proxy_host_access_list(self.host_id, target_id)
        if updated_host:
            self.host = updated_host
        self.async_write_ha_state()

    @property
    def extra_state_attributes(self):
        """Return device state attributes."""
        host = self.coordinator.api.proxy_hosts_data.get(self.host_id, self.host)
        access_list_id = host.get("access_list_id", 0) if host else 0
        return {
            "id": host.get("id", self.host["id"]),
            "domain_names": host.get("domain_names", self.host.get("domain_names", [])),
            "access_list_id": access_list_id,
        }
