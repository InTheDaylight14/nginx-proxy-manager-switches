"""Test certificate entity naming and attributes."""
from unittest.mock import MagicMock

from custom_components.npm_switches.button import NpmSwitchesCertificateRenewButton
from custom_components.npm_switches.entity import certificate_label
from custom_components.npm_switches.sensor import NpmSwitchesCertSensor


def _cert(domains):
    return {
        "id": 7,
        "provider": "letsencrypt",
        "domain_names": domains,
        "created_on": "2026-01-01 00:00:00",
        "modified_on": "2026-01-01 00:00:00",
        "expires_on": "2027-01-01 00:00:00",
    }


def test_certificate_label():
    """One domain, several domains, and none."""
    assert certificate_label(_cert(["a.com"])) == "a.com"
    assert certificate_label(_cert(["a.com", "*.a.com"])) == "a.com (+1 more)"
    assert certificate_label(_cert(["a.com", "b.com", "c.com"])) == "a.com (+2 more)"
    assert certificate_label(_cert([])) == "7"


def _entities(cert):
    coordinator = MagicMock()
    coordinator.api.get_certificate.return_value = cert
    entry = MagicMock(entry_id="test")
    entry.data = {}
    return (
        NpmSwitchesCertSensor(coordinator, entry, cert),
        NpmSwitchesCertificateRenewButton(coordinator, entry, cert),
    )


def test_multi_domain_names_and_unique_ids():
    """Names note extra domains; unique ids stay keyed on the cert id."""
    sensor, button = _entities(_cert(["a.com", "*.a.com", "b.com"]))
    assert sensor.name == "Certificate a.com (+2 more)"
    assert button.name == "Renew Certificate a.com (+2 more)"
    assert sensor.unique_id == "test _cert_ 7"
    assert button.unique_id == "test _renew_cert_ 7"


def test_certificate_without_domains_does_not_crash():
    """A cert with no domain names falls back to its id."""
    sensor, button = _entities(_cert([]))
    assert sensor.name == "Certificate 7"
    assert button.name == "Renew Certificate 7"


def test_button_exposes_certificate_attributes():
    """The renew button lists the domains it renews."""
    _, button = _entities(_cert(["a.com", "*.a.com"]))
    assert button.extra_state_attributes == {
        "id": 7,
        "provider": "letsencrypt",
        "domain_names": ["a.com", "*.a.com"],
    }
