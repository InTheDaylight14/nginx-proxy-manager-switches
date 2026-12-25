"""NPM Switches Entity class"""
from homeassistant.core import callback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.helpers.device_registry import DeviceInfo

from .const import (
    DOMAIN,
    CONF_NPM_URL,
    CONF_AUTO_ADD_HOSTS,
    DEFAULT_AUTO_ADD_HOSTS,
)

DEVICE_NAME = "NPM"


def host_unique_id(entry_id, host_type, host_id, suffix=None):
    """Build a stable unique id from the NPM host type and id.

    NPM ids are unique per host type, so (entry, type, id) never collides and
    does not change when a domain name, port or stream URL is edited.
    """
    unique_id = f"{entry_id}_{host_type}_{host_id}"
    return f"{unique_id}_{suffix}" if suffix else unique_id


def certificate_label(certificate):
    """Name a certificate by its first domain, noting any others.

    ``example.com`` for one domain, ``example.com (+2 more)`` for several, and
    ``<id>`` when NPM reports no domains at all.
    """
    domains = certificate.get("domain_names") or []
    if not domains:
        return str(certificate.get("id"))
    if len(domains) == 1:
        return domains[0]
    return f"{domains[0]} (+{len(domains) - 1} more)"


def auto_add_hosts(entry):
    """Return True if hosts created in NPM should be added while running."""
    return entry.options.get(
        CONF_AUTO_ADD_HOSTS,
        entry.data.get(CONF_AUTO_ADD_HOSTS, DEFAULT_AUTO_ADD_HOSTS),
    )


def async_add_new_entities(
    coordinator, entry, async_add_entities, get_items, factory, listen=True
):
    """Add an entity for each NPM item, now and, if listen, when new ones appear.

    get_items returns the coordinator's current {id: item} dict. Ids already
    handled are remembered, so an item that vanishes and returns is not added
    twice; its existing entity just becomes available again.
    """
    known = set()

    @callback
    def _add_new():
        items = get_items() or {}
        new_ids = [item_id for item_id in items if item_id not in known]
        if not new_ids:
            return
        known.update(new_ids)
        async_add_entities([factory(items[item_id]) for item_id in new_ids])

    _add_new()
    if listen:
        entry.async_on_unload(coordinator.async_add_listener(_add_new))


class NpmSwitchesEntity(CoordinatorEntity):
    """Init NPM user device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, config_entry):
        super().__init__(coordinator)
        self.host = None
        self._attr_name = None
        self.entity_id = None
        self.config_entry = config_entry
        self.host_id = None
        self.coordinator = coordinator
        self._attr_unique_id = None
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self.config_entry.entry_id)},
            name=DEVICE_NAME,
            manufacturer="Nginx Proxy Manager",
            configuration_url=self.config_entry.data.get(CONF_NPM_URL),
        )
