"""Sensor platform for NPM Switches."""
from datetime import datetime
from typing import Optional

from homeassistant.components.sensor import SensorEntity, SensorDeviceClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.util import dt

from .const import (
    DOMAIN,
    CONF_INDLUDE_PROXY,
    CONF_INCLUDE_REDIR,
    CONF_INCLUDE_STREAMS,
    CONF_INCLUDE_DEAD,
    CONF_INCLUDE_SENSORS,
    CONF_INCLUDE_CERTS,
    DEFAULT_INDLUDE_PROXY,
    DEFAULT_INCLUDE_REDIR,
    DEFAULT_INCLUDE_STREAMS,
    DEFAULT_INCLUDE_DEAD,
    DEFAULT_INCLUDE_SENSORS,
    DEFAULT_INCLUDE_CERTS,
)
from .entity import NpmSwitchesEntity, async_sync_entities, certificate_label
from . import NpmSwitchesUpdateCoordinator


async def async_setup_entry(hass, entry, async_add_entities):
    """Setup sensor platform."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    api = hass.data[DOMAIN][entry.entry_id].api
    entities = []

    include_sensors = entry.options.get(
        CONF_INCLUDE_SENSORS,
        entry.data.get(CONF_INCLUDE_SENSORS, DEFAULT_INCLUDE_SENSORS),
    )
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
    include_certs = entry.options.get(
        CONF_INCLUDE_CERTS,
        entry.data.get(CONF_INCLUDE_CERTS, DEFAULT_INCLUDE_CERTS),
    )

    if include_sensors:
        if include_proxy:
            entities.append(NpmSwitchesProxySensor(coordinator, entry, "enabled"))
            entities.append(NpmSwitchesProxySensor(coordinator, entry, "disabled"))
        if include_redir:
            entities.append(NpmSwitchesRedirSensor(coordinator, entry, "enabled"))
            entities.append(NpmSwitchesRedirSensor(coordinator, entry, "disabled"))
        if include_streams:
            entities.append(NpmSwitchesStreamSensor(coordinator, entry, "enabled"))
            entities.append(NpmSwitchesStreamSensor(coordinator, entry, "disabled"))
        if include_dead:
            entities.append(NpmSwitchesDeadSensor(coordinator, entry, "enabled"))
            entities.append(NpmSwitchesDeadSensor(coordinator, entry, "disabled"))

    async_add_entities(entities, True)

    if include_certs:
        async_sync_entities(
            coordinator,
            entry,
            async_add_entities,
            lambda: api.certificates_data,
            lambda cert: NpmSwitchesCertSensor(coordinator, entry, cert),
            domain="sensor",
            prefix=f"{entry.entry_id} _cert_ ",
        )


class NpmSwitchesProxySensor(NpmSwitchesEntity, SensorEntity):
    """NPM Switches Proxy Sensor class."""

    def __init__(
        self,
        coordinator: NpmSwitchesUpdateCoordinator,
        entry: ConfigEntry,
        name: str,
    ) -> None:
        """Initialize proxy switch entity."""
        super().__init__(coordinator, entry)
        self.host_id = name
        self.sensor_name = self.host_id
        self._attr_name = "Proxy Hosts " + self.sensor_name.capitalize()
        self._attr_unique_id = f"{entry.entry_id} {self.name}"

    @property
    def native_value(self):
        """Return the native value of the sensor."""
        if self.sensor_name == "enabled":
            return self.coordinator.api.num_proxy_enabled
        return self.coordinator.api.num_proxy_disabled

    @property
    def icon(self):
        """Return the icon of the sensor."""
        return "mdi:counter"

class NpmSwitchesRedirSensor(NpmSwitchesEntity, SensorEntity):
    """NPM Switches Redir Sensor class."""

    def __init__(
        self,
        coordinator: NpmSwitchesUpdateCoordinator,
        entry: ConfigEntry,
        name: str,
    ) -> None:
        """Initialize proxy switch entity."""
        super().__init__(coordinator, entry)
        self.host_id = name
        self.sensor_name = self.host_id
        self._attr_name = "Redirection Hosts " + self.sensor_name.capitalize()
        self._attr_unique_id = f"{entry.entry_id} {self.name}"

    @property
    def native_value(self):
        """Return the native value of the sensor."""
        if self.sensor_name == "enabled":
            return self.coordinator.api.num_redir_enabled
        return self.coordinator.api.num_redir_disabled

    @property
    def icon(self):
        """Return the icon of the sensor."""
        return "mdi:counter"

class NpmSwitchesStreamSensor(NpmSwitchesEntity, SensorEntity):
    """NPM Switches Stream Sensor class."""

    def __init__(
        self,
        coordinator: NpmSwitchesUpdateCoordinator,
        entry: ConfigEntry,
        name: str,
    ) -> None:
        """Initialize proxy switch entity."""
        super().__init__(coordinator, entry)
        self.host_id = name
        self.sensor_name = self.host_id
        self._attr_name = "Stream Hosts " + self.sensor_name.capitalize()
        self._attr_unique_id = f"{entry.entry_id} {self.name}"

    @property
    def native_value(self):
        """Return the native value of the sensor."""
        if self.sensor_name == "enabled":
            return self.coordinator.api.num_stream_enabled
        return self.coordinator.api.num_stream_disabled

    @property
    def icon(self):
        """Return the icon of the sensor."""
        return "mdi:counter"

class NpmSwitchesDeadSensor(NpmSwitchesEntity, SensorEntity):
    """NPM Switches Dead Sensor class."""

    def __init__(
        self,
        coordinator: NpmSwitchesUpdateCoordinator,
        entry: ConfigEntry,
        name: str,
    ) -> None:
        """Initialize proxy switch entity."""
        super().__init__(coordinator, entry)
        self.host_id = name
        self.sensor_name = self.host_id
        self._attr_name = "404 Hosts " + self.sensor_name.capitalize()
        self._attr_unique_id = f"{entry.entry_id} {self.name}"

    @property
    def native_value(self):
        """Return the native value of the sensor."""
        if self.sensor_name == "enabled":
            return self.coordinator.api.num_dead_enabled
        return self.coordinator.api.num_dead_disabled

    @property
    def icon(self):
        """Return the icon of the sensor."""
        return "mdi:counter"

class NpmSwitchesCertSensor(NpmSwitchesEntity, SensorEntity):
    """NPM Switches Cert Sensor class."""

    def __init__(
        self,
        coordinator: NpmSwitchesUpdateCoordinator,
        entry: ConfigEntry,
        certificate: dict,
    ) -> None:
        """Initialize Cert expire sensor entity."""
        super().__init__(coordinator, entry)
        self.cert_id = str(certificate["id"])
        self._attr_name = "Certificate " + certificate_label(certificate)
        self._attr_unique_id = f"{entry.entry_id} {"_cert_"} {self.cert_id}"
        self._attr_device_class = SensorDeviceClass.TIMESTAMP
        self._expires_on: Optional[datetime] = None

    @property
    def available(self):
        """Unavailable once the certificate has been deleted in NPM."""
        return super().available and self.cert_id in (
            self.coordinator.api.certificates_data or {}
        )

    @property
    def native_value(self):
        """Return the native value of the sensor."""

        certificate = self.coordinator.api.get_certificate(self.cert_id)
        local_expiration = dt.parse_datetime(certificate["expires_on"])
        self._expires_on = dt.as_utc(local_expiration)

        return self._expires_on

    @property
    def icon(self):
        """Return the icon of the sensor."""
        return "mdi:lock-clock"

    @property
    def extra_state_attributes(self):
        """Return device state attributes."""
        certificate = self.coordinator.api.get_certificate(self.cert_id)

        return {
            "id": certificate["id"],
            "provider": certificate["provider"],
            "domain_names": certificate["domain_names"],
            "created_on": certificate["created_on"],
            "modified_on": certificate["modified_on"],
        }