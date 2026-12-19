"""Migrate entity registry unique ids to the host_type/host_id based format."""
import logging

from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN
from .entity import host_unique_id

_LOGGER = logging.getLogger(__name__)

# (platform, api data attribute, host_type, legacy name builder, suffix)
_DOMAIN_NAME = lambda host: host["domain_names"][0].replace(".", " ").capitalize()
_LEGACY = (
    ("switch", "proxy_hosts_data", "proxy-hosts", lambda h: "Proxy " + _DOMAIN_NAME(h), None),
    ("switch", "redir_hosts_data", "redirection-hosts", lambda h: "Redirect " + _DOMAIN_NAME(h), None),
    ("switch", "stream_hosts_data", "streams", lambda h: "Stream " + str(h["incoming_port"]), None),
    ("switch", "dead_hosts_data", "dead-hosts", lambda h: "404 " + _DOMAIN_NAME(h), None),
    ("select", "proxy_hosts_data", "proxy-hosts", lambda h: "Proxy " + _DOMAIN_NAME(h) + " Access List", "access_list"),
)


def async_migrate_unique_ids(hass: HomeAssistant, entry: ConfigEntry, api) -> None:
    """Rewrite legacy "<entry_id> <name>" unique ids in place.

    Updating the registry entry keeps the entity_id, history, area, name and
    customizations. Safe to run on every setup: already migrated entities are
    simply not found under the legacy id.

    Legacy ids collided when two hosts shared a name (e.g. streams with the
    same port). Only the first host registered under a legacy id, so the first
    host in API order inherits it; the others become new entities.
    """
    registry = er.async_get(hass)
    claimed: set[tuple[str, str]] = set()

    for platform, attr, host_type, legacy_name, suffix in _LEGACY:
        hosts = getattr(api, attr, None) or {}
        for host_id, host in hosts.items():
            try:
                old_uid = f"{entry.entry_id} {legacy_name(host)}"
            except (KeyError, IndexError, TypeError):
                continue
            if (platform, old_uid) in claimed:
                continue
            entity_id = registry.async_get_entity_id(platform, DOMAIN, old_uid)
            if entity_id is None:
                continue
            claimed.add((platform, old_uid))
            new_uid = host_unique_id(entry.entry_id, host_type, str(host_id), suffix)
            if registry.async_get_entity_id(platform, DOMAIN, new_uid):
                continue
            _LOGGER.debug("Migrating %s unique id %r -> %r", entity_id, old_uid, new_uid)
            registry.async_update_entity(entity_id, new_unique_id=new_uid)
