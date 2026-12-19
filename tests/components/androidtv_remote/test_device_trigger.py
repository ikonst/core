"""Tests for Android TV Remote device triggers."""

from unittest.mock import MagicMock

import pytest
from pytest_homeassistant.common import MockConfigEntry, async_get_device_automations

from homeassistant.components import automation
from homeassistant.components.androidtv_remote import device_trigger
from homeassistant.components.androidtv_remote.const import DOMAIN
from homeassistant.components.device_automation import (
    DeviceAutomationType,
    InvalidDeviceAutomationConfig,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component

MEDIA_PLAYER_ENTITY = "media_player.my_android_tv"
REMOTE_ENTITY = "remote.my_android_tv"


async def test_get_triggers(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    mock_config_entry: MockConfigEntry,
    mock_api: MagicMock,
) -> None:
    """Test we get the expected triggers."""
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, mock_config_entry.unique_id), mock_config_entry.entry_id
    )
    assert device is not None

    turn_on_trigger = {
        "platform": "device",
        "domain": DOMAIN,
        "type": "androidtv_remote.turn_on",
        "device_id": device.id,
        "metadata": {},
    }

    triggers = await async_get_device_automations(
        hass, DeviceAutomationType.TRIGGER, device.id
    )
    assert turn_on_trigger in triggers


async def test_if_fires_on_turn_on_request(
    hass: HomeAssistant,
    service_calls: list[ServiceCall],
    device_registry: dr.DeviceRegistry,
    mock_config_entry: MockConfigEntry,
    mock_api: MagicMock,
) -> None:
    """Test turn_on triggers fire when disconnected and native POWER is used when connected."""
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, mock_config_entry.unique_id), mock_config_entry.entry_id
    )
    assert device is not None

    assert await async_setup_component(
        hass,
        automation.DOMAIN,
        {
            automation.DOMAIN: [
                {
                    "trigger": {
                        "platform": "device",
                        "domain": DOMAIN,
                        "device_id": device.id,
                        "type": "androidtv_remote.turn_on",
                    },
                    "action": {
                        "service": "test.automation",
                        "data_template": {
                            "some": "{{ trigger.device_id }}",
                            "id": "{{ trigger.id }}",
                        },
                    },
                },
                {
                    "trigger": {
                        "platform": "androidtv_remote.turn_on",
                        "entity_id": MEDIA_PLAYER_ENTITY,
                    },
                    "action": {
                        "service": "test.automation",
                        "data_template": {
                            "some": MEDIA_PLAYER_ENTITY,
                            "id": "{{ trigger.id }}",
                        },
                    },
                },
            ],
        },
    )

    # When connected and off, native POWER key is used (trigger does not fire).
    mock_api._on_is_on_updated(False)
    assert hass.states.is_state(MEDIA_PLAYER_ENTITY, STATE_OFF)
    assert hass.states.is_state(REMOTE_ENTITY, STATE_OFF)

    await hass.services.async_call(
        "media_player",
        "turn_on",
        {"entity_id": MEDIA_PLAYER_ENTITY},
        blocking=True,
    )
    mock_api.send_key_command.assert_called_once_with("POWER", "SHORT")
    assert len(service_calls) == 1

    # When disconnected with a turn_on trigger attached, entities report off and fire triggers.
    mock_api.send_key_command.reset_mock()
    service_calls.clear()
    mock_api._on_is_on_updated(True)
    assert hass.states.is_state(MEDIA_PLAYER_ENTITY, STATE_ON)

    mock_api._on_is_available_updated(False)
    assert hass.states.is_state(MEDIA_PLAYER_ENTITY, STATE_OFF)
    assert hass.states.is_state(REMOTE_ENTITY, STATE_OFF)

    # Turning off while disconnected is a no-op.
    await hass.services.async_call(
        "media_player",
        "turn_off",
        {"entity_id": MEDIA_PLAYER_ENTITY},
        blocking=True,
    )
    await hass.services.async_call(
        "remote",
        "turn_off",
        {"entity_id": REMOTE_ENTITY},
        blocking=True,
    )
    mock_api.send_key_command.assert_not_called()

    service_calls.clear()
    await hass.services.async_call(
        "media_player",
        "turn_on",
        {"entity_id": MEDIA_PLAYER_ENTITY},
        blocking=True,
    )

    mock_api.send_key_command.assert_not_called()
    assert len(service_calls) == 3
    assert service_calls[1].data["some"] == device.id
    assert service_calls[1].data["id"] == 0
    assert service_calls[2].data["some"] == MEDIA_PLAYER_ENTITY
    assert service_calls[2].data["id"] == 0

    # Remote turn_on while disconnected also fires triggers.
    service_calls.clear()
    await hass.services.async_call(
        "remote",
        "turn_on",
        {"entity_id": REMOTE_ENTITY},
        blocking=True,
    )
    mock_api.send_key_command.assert_not_called()
    assert len(service_calls) == 3
    assert service_calls[1].data["some"] == device.id
    assert service_calls[2].data["some"] == MEDIA_PLAYER_ENTITY


async def test_device_trigger_valid_when_setup_retry(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Test device trigger validates when config entry is in SETUP_RETRY."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        state=ConfigEntryState.SETUP_RETRY,
        data={"host": "1.2.3.4", "name": "My Android TV", "mac": "1A:2B:3C:4D:5E:6F"},
        unique_id="1a:2b:3c:4d:5e:6f",
        minor_version=2,
    )
    entry.add_to_hass(hass)

    device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "1a:2b:3c:4d:5e:6f")},
    )

    config = {
        "platform": "device",
        "domain": DOMAIN,
        "device_id": device.id,
        "type": "androidtv_remote.turn_on",
    }

    validated = await device_trigger.async_validate_trigger_config(hass, config)
    assert validated == config


async def test_invalid_trigger_raises(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_api: MagicMock,
) -> None:
    """Test invalid trigger platform or device id raises."""
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    # Test wrong trigger platform type
    with pytest.raises(HomeAssistantError) as trigger_exc_info:
        await device_trigger.async_attach_trigger(
            hass,
            {"type": "wrong.type", "device_id": "invalid_device_id"},
            MagicMock(),
            {
                "domain": DOMAIN,
                "name": "test",
                "variables": {},
                "trigger_data": {
                    "id": "0",
                    "idx": "0",
                    "alias": None,
                },
            },
        )
    assert trigger_exc_info.value.translation_domain == DOMAIN
    assert trigger_exc_info.value.translation_key == "unhandled_trigger_type"

    # Test invalid device id
    with pytest.raises(InvalidDeviceAutomationConfig) as exc_info:
        await device_trigger.async_validate_trigger_config(
            hass,
            {
                "platform": "device",
                "domain": DOMAIN,
                "type": "androidtv_remote.turn_on",
                "device_id": "invalid_device_id",
            },
        )
    assert exc_info.value.translation_domain == DOMAIN
    assert exc_info.value.translation_key == "device_not_valid"


@pytest.mark.parametrize(
    ("domain", "entry_state", "expected_translation_key"),
    [
        (
            DOMAIN,
            ConfigEntryState.NOT_LOADED,
            "device_config_entry_not_loaded",
        ),
        (
            "fake",
            ConfigEntryState.LOADED,
            "device_not_valid",
        ),
    ],
)
async def test_invalid_entry_raises(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    mock_config_entry: MockConfigEntry,
    mock_api: MagicMock,
    domain: str,
    entry_state: ConfigEntryState,
    expected_translation_key: str,
) -> None:
    """Test device id not loaded or from another domain raises."""
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    entry = MockConfigEntry(domain=domain, state=entry_state, data={})
    entry.add_to_hass(hass)

    device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("fake", "fake")}
    )

    config = {
        "platform": "device",
        "domain": DOMAIN,
        "device_id": device.id,
        "type": "androidtv_remote.turn_on",
    }

    with pytest.raises(InvalidDeviceAutomationConfig) as exc_info:
        await device_trigger.async_validate_trigger_config(hass, config)
    assert exc_info.value.translation_domain == DOMAIN
    assert exc_info.value.translation_key == expected_translation_key
