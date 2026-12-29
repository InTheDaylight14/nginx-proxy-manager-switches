"""NPM Switches Entity class"""
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN, CONF_NPM_URL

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


def async_sync_entities(
    coordinator,
    entry,
    async_add_entities,
    get_items,
    factory,
    *,
    domain,
    prefix,
    suffix="",
):
    """Keep one entity per NPM item, at setup and after every update.

    get_items returns the coordinator's current {id: item} dict. Entities are
    added for new ids. Registry entries whose unique id is prefix + id + suffix
    are removed once NPM no longer lists that id, including items deleted while
    Home Assistant was not running. Nothing is removed after a failed update.
    """
    known = set()

    @callback
    def _sync():
        items = get_items()
        if items is None or not coordinator.last_update_success:
            return

        registry = er.async_get(coordinator.hass)
        for registered in er.async_entries_for_config_entry(registry, entry.entry_id):
            unique_id = registered.unique_id
            if registered.domain != domain or not (
                unique_id.startswith(prefix) and unique_id.endswith(suffix)
            ):
                continue
            item_id = unique_id[len(prefix) : len(unique_id) - len(suffix)]
            if item_id.isdigit() and item_id not in items:
                registry.async_remove(registered.entity_id)

        known.intersection_update(items)
        new_ids = [item_id for item_id in items if item_id not in known]
        if new_ids:
            known.update(new_ids)
            async_add_entities([factory(items[item_id]) for item_id in new_ids])

    _sync()
    entry.async_on_unload(coordinator.async_add_listener(_sync))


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
