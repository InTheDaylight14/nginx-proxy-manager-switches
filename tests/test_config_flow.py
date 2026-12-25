"""Test integration_blueprint config flow."""
from unittest.mock import patch

from homeassistant import config_entries, data_entry_flow
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.npm_switches.const import (
    CONF_AUTO_ADD_HOSTS,
    CONF_INCLUDE_ACCESS_LISTS,
    CONF_INCLUDE_CERTS,
    CONF_INCLUDE_DEAD,
    CONF_INCLUDE_REDIR,
    CONF_INCLUDE_SENSORS,
    CONF_INCLUDE_STREAMS,
    CONF_INDLUDE_PROXY,
    DOMAIN,
)

from .const import MOCK_CONFIG


# This fixture bypasses the actual setup of the integration
# since we only want to test the config flow. We test the
# actual functionality of the integration in other test modules.
@pytest.fixture(autouse=True)
def bypass_setup_fixture():
    """Prevent setup."""
    with patch("custom_components.npm_switches.async_setup", return_value=True,), patch(
        "custom_components.npm_switches.async_setup_entry",
        return_value=True,
    ):
        yield


# Here we simiulate a successful config flow from the backend.
# Note that we use the `bypass_get_data` fixture here because
# we want the config flow validation to succeed during the test.
async def test_successful_config_flow(hass, bypass_new_token):
    """Test a successful config flow."""
    # Initialize a config flow
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    #     # Check that the config flow shows the user form as the first step
    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["step_id"] == "user"

    # If a user were to enter `test_username` for username and `test_password`
    # for password, it would result in this function call
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input=MOCK_CONFIG
    )

    # Check that the config flow is complete and a new entry is created with
    # the input data
    assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
    assert result["title"] == "test:81"
    assert result["data"]["clean_npm_url"] == "test_81"
    assert {**result["data"]}.items() >= MOCK_CONFIG.items()
    assert result["result"]


# In this case, we want to simulate a failure during the config flow.
# We use the `error_on_get_data` mock instead of `bypass_get_data`
# (note the function parameters) to raise an Exception during
# validation of the input config.
async def test_failed_config_flow(hass, error_on_get_new_token):
    """Test a failed config flow due to credential validation failure."""
    print("Can I see this?")
    assert True
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input=MOCK_CONFIG
    )

    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["errors"] == {"base": "auth"}


# Our config flow also has an options flow, so we must test it as well.
async def test_options_flow(hass):
    """Test an options flow."""
    # Create a new MockConfigEntry and add to HASS (we're bypassing config
    # flow entirely)
    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG, entry_id="test")
    entry.add_to_hass(hass)

    # Initialize an options flow
    result = await hass.config_entries.options.async_init(entry.entry_id)

    # Verify that the first options step is a user form
    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["step_id"] == "user"

    # Enter some fake data into the form
    options = {
        CONF_INCLUDE_SENSORS: False,
        CONF_INDLUDE_PROXY: True,
        CONF_INCLUDE_REDIR: False,
        CONF_INCLUDE_STREAMS: False,
        CONF_INCLUDE_DEAD: False,
        CONF_INCLUDE_CERTS: False,
        CONF_INCLUDE_ACCESS_LISTS: False,
        CONF_AUTO_ADD_HOSTS: False,
    }
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], user_input=options
    )

    # Verify that the flow finishes and the options were stored
    assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
    assert entry.options == options
