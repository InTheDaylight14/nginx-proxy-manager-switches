"""Test reconfiguring an entry's URL and credentials."""
from unittest.mock import patch

from homeassistant import data_entry_flow
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.npm_switches.api import NpmSwitchesConnectionError
from custom_components.npm_switches.const import (
    CONF_NPM_URL,
    CONF_PASSWORD,
    CONF_USERNAME,
    DOMAIN,
)

from .const import MOCK_CONFIG

TOKEN = "custom_components.npm_switches.NpmSwitchesApiClient.async_get_new_token"
SETUP = "custom_components.npm_switches.async_setup_entry"


def _entry(hass, title="test:81", entry_id="test"):
    entry = MockConfigEntry(
        domain=DOMAIN, data=dict(MOCK_CONFIG), entry_id=entry_id, title=title
    )
    entry.add_to_hass(hass)
    return entry


async def _start(hass, entry):
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    return result


async def test_reconfigure_updates_entry(hass, bypass_new_token):
    """New URL/user/pass are stored, title follows the URL, entry id is kept."""
    entry = _entry(hass)
    with patch(SETUP, return_value=True):
        result = await _start(hass, entry)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            user_input={
                CONF_NPM_URL: "http://10.0.0.5:81/",
                CONF_USERNAME: "new_user",
                CONF_PASSWORD: "new_pass",
            },
        )
        await hass.async_block_till_done()

    assert result["type"] == data_entry_flow.FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.entry_id == "test"
    assert entry.title == "10.0.0.5:81"
    assert entry.data[CONF_NPM_URL] == "http://10.0.0.5:81"
    assert entry.data[CONF_USERNAME] == "new_user"
    assert entry.data[CONF_PASSWORD] == "new_pass"
    assert entry.data["clean_npm_url"] == "10_0_0_5_81"


async def test_reconfigure_blank_password_keeps_existing(hass, bypass_new_token):
    """Leaving the password blank keeps the stored password."""
    entry = _entry(hass)
    with patch(SETUP, return_value=True):
        result = await _start(hass, entry)
        await hass.config_entries.flow.async_configure(
            result["flow_id"],
            user_input={CONF_NPM_URL: "http://test:81", CONF_USERNAME: "other"},
        )
        await hass.async_block_till_done()

    assert entry.data[CONF_USERNAME] == "other"
    assert entry.data[CONF_PASSWORD] == MOCK_CONFIG[CONF_PASSWORD]


async def test_reconfigure_errors_keep_entry(hass):
    """A connection or auth failure re-shows the form and changes nothing."""
    entry = _entry(hass)
    for exc, error in ((NpmSwitchesConnectionError(), "cannot_connect"), (Exception(), "auth")):
        with patch(TOKEN, side_effect=exc):
            result = await _start(hass, entry)
            result = await hass.config_entries.flow.async_configure(
                result["flow_id"],
                user_input={
                    CONF_NPM_URL: "http://bad:81",
                    CONF_USERNAME: "u",
                    CONF_PASSWORD: "p",
                },
            )
        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["errors"] == {"base": error}
        assert entry.data[CONF_NPM_URL] == MOCK_CONFIG[CONF_NPM_URL]


async def test_reconfigure_rejects_url_of_other_entry(hass, bypass_new_token):
    """Can't point one entry at an instance another entry already uses."""
    entry = _entry(hass)
    _entry(hass, title="10.0.0.5:81", entry_id="other")
    result = await _start(hass, entry)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_NPM_URL: "http://10.0.0.5:81",
            CONF_USERNAME: "u",
            CONF_PASSWORD: "p",
        },
    )
    assert result["type"] == data_entry_flow.FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.title == "test:81"
