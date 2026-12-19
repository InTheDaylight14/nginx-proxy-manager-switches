"""Button platform for NPM Switches."""

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry

from .const import DOMAIN, CONF_INCLUDE_CERTS, DEFAULT_INCLUDE_CERTS
from .entity import NpmSwitchesEntity, certificate_label
from . import NpmSwitchesUpdateCoordinator


async def async_setup_entry(hass, entry, async_add_entities):
    """Setup button platform."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    api = hass.data[DOMAIN][entry.entry_id].api
    certificates = await api.get_certificates()
    entities = []

    include_certs = entry.options.get(
        CONF_INCLUDE_CERTS,
        entry.data.get(CONF_INCLUDE_CERTS, DEFAULT_INCLUDE_CERTS),
    )

    if include_certs:
        for cert in certificates.values():
            entities.append(NpmSwitchesCertificateRenewButton(coordinator, entry, cert))

    async_add_entities(entities, True)

class NpmSwitchesCertificateRenewButton(NpmSwitchesEntity, ButtonEntity):
    """NPM Switches Certificate Renew Button Class."""

    def __init__(
        self,
        coordinator: NpmSwitchesUpdateCoordinator,
        entry: ConfigEntry,
        certificate: dict,
    ) -> None:
        """Initialize cert renew button."""
        super().__init__(coordinator, entry)
        self.cert_id = str(certificate["id"])
        self._attr_name = "Renew Certificate " + certificate_label(certificate)
        self._attr_unique_id = f"{entry.entry_id} {"_renew_cert_"} {self.cert_id}"
        self._attr_icon = "mdi:refresh"

    @property
    def extra_state_attributes(self):
        """Return the certificate details this button renews."""
        certificate = self.coordinator.api.get_certificate(self.cert_id)
        return {
            "id": certificate["id"],
            "provider": certificate["provider"],
            "domain_names": certificate["domain_names"],
        }

    async def async_press(self) -> None:
        """Handle the button press."""
        await self.coordinator.api.renew_certificate(self.cert_id)