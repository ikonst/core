"""Tests for Android TV Remote automation triggers."""

from typing import Any
from unittest.mock import MagicMock, patch

import probatio
import pytest
from pytest_homeassistant.common import MockConfigEntry, MockEntity, MockEntityPlatform

from homeassistant.components import automation
from homeassistant.components.androidtv_remote.const import DOMAIN
from homeassistant.components.automation import AutomationService
from homeassistant.const import (
    ATTR_DEVICE_ID,
    ATTR_ENTITY_ID,
    STATE_OFF,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.trigger import async_validate_trigger_config
from homeassistant.setup import async_setup_component

MEDIA_PLAYER_ENTITY = "media_player.my_android_tv"
REMOTE_ENTITY = "remote.my_android_tv"


async def test_turn_on_trigger_device_id(
    hass: HomeAssistant,
    service_calls: list[ServiceCall],
    device_registry: dr.DeviceRegistry,
    mock_config_entry: MockConfigEntry,
    mock_api: MagicMock,
) -> None:
    """Test turn_on trigger by device_id and availability transitions on reload."""
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, mock_config_entry.unique_id), mock_config_entry.entry_id
    )
    assert device is not None

    mock_api._on_is_available_updated(False)
    assert hass.states.is_state(MEDIA_PLAYER_ENTITY, STATE_UNAVAILABLE)
    assert hass.states.is_state(REMOTE_ENTITY, STATE_UNAVAILABLE)

    assert await async_setup_component(
        hass,
        automation.DOMAIN,
        {
            automation.DOMAIN: [
                {
                    "trigger": {
                        "platform": "androidtv_remote.turn_on",
                        "device_id": device.id,
                    },
                    "action": {
                        "service": "test.automation",
                        "data_template": {
                            "some": device.id,
                            "id": "{{ trigger.id }}",
                        },
                    },
                },
            ],
        },
    )

    # Attaching the trigger makes the disconnected entities available as off.
    assert hass.states.is_state(MEDIA_PLAYER_ENTITY, STATE_OFF)
    assert hass.states.is_state(REMOTE_ENTITY, STATE_OFF)

    await hass.services.async_call(
        "media_player",
        "turn_on",
        {"entity_id": MEDIA_PLAYER_ENTITY},
        blocking=True,
    )

    assert len(service_calls) == 2
    assert service_calls[1].data["some"] == device.id
    assert service_calls[1].data["id"] == 0

    # Removing the automation reverts disconnected entities back to unavailable.
    with patch("homeassistant.config.load_yaml_dict", return_value={}):
        await hass.services.async_call(
            automation.DOMAIN, AutomationService.RELOAD, blocking=True
        )

    assert hass.states.is_state(MEDIA_PLAYER_ENTITY, STATE_UNAVAILABLE)
    assert hass.states.is_state(REMOTE_ENTITY, STATE_UNAVAILABLE)


@pytest.mark.parametrize("entity_id", [MEDIA_PLAYER_ENTITY, REMOTE_ENTITY])
async def test_turn_on_trigger_entity_id(
    hass: HomeAssistant,
    service_calls: list[ServiceCall],
    mock_config_entry: MockConfigEntry,
    mock_api: MagicMock,
    entity_id: str,
) -> None:
    """Test turn_on triggers by entity_id firing."""
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert await async_setup_component(
        hass,
        automation.DOMAIN,
        {
            automation.DOMAIN: [
                {
                    "trigger": {
                        "platform": "androidtv_remote.turn_on",
                        "entity_id": entity_id,
                    },
                    "action": {
                        "service": "test.automation",
                        "data_template": {
                            "some": entity_id,
                            "id": "{{ trigger.id }}",
                        },
                    },
                },
            ],
        },
    )

    mock_api._on_is_available_updated(False)
    assert hass.states.is_state(entity_id, STATE_OFF)

    await hass.services.async_call(
        entity_id.split(".", maxsplit=1)[0],
        "turn_on",
        {"entity_id": entity_id},
        blocking=True,
    )

    assert len(service_calls) == 2
    assert service_calls[1].data["some"] == entity_id
    assert service_calls[1].data["id"] == 0


@pytest.mark.parametrize("option", [ATTR_DEVICE_ID, ATTR_ENTITY_ID])
async def test_turn_on_trigger_options(
    hass: HomeAssistant,
    service_calls: list[ServiceCall],
    device_registry: dr.DeviceRegistry,
    mock_config_entry: MockConfigEntry,
    mock_api: MagicMock,
    option: str,
) -> None:
    """Test the options form the automation editor saves."""
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, mock_config_entry.unique_id), mock_config_entry.entry_id
    )
    assert device is not None
    value = {ATTR_DEVICE_ID: device.id, ATTR_ENTITY_ID: MEDIA_PLAYER_ENTITY}[option]

    assert await async_setup_component(
        hass,
        automation.DOMAIN,
        {
            automation.DOMAIN: [
                {
                    "trigger": {
                        "trigger": "androidtv_remote.turn_on",
                        "options": {option: [value]},
                    },
                    "action": {
                        "service": "test.automation",
                        "data_template": {"some": "{{ trigger.device_id }}"},
                    },
                },
            ],
        },
    )

    mock_api._on_is_available_updated(False)
    await hass.services.async_call(
        "media_player",
        "turn_on",
        {"entity_id": MEDIA_PLAYER_ENTITY},
        blocking=True,
    )

    assert len(service_calls) == 2
    assert service_calls[1].data["some"] == device.id


async def test_unknown_trigger_platform_type(
    hass: HomeAssistant,
    caplog: pytest.LogCaptureFixture,
    mock_config_entry: MockConfigEntry,
    mock_api: MagicMock,
) -> None:
    """Test unknown trigger platform type."""
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    await async_setup_component(
        hass,
        automation.DOMAIN,
        {
            automation.DOMAIN: [
                {
                    "trigger": {
                        "platform": "androidtv_remote.unknown",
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

    assert "Invalid trigger 'androidtv_remote.unknown' specified" in caplog.text


async def test_trigger_invalid_entity_id(
    hass: HomeAssistant,
    caplog: pytest.LogCaptureFixture,
    mock_config_entry: MockConfigEntry,
    mock_api: MagicMock,
) -> None:
    """Test turn on trigger using invalid entity_id."""
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    platform = MockEntityPlatform(hass)

    invalid_entity = f"{DOMAIN}.invalid"
    await platform.async_add_entities([MockEntity(name=invalid_entity)])

    await async_setup_component(
        hass,
        automation.DOMAIN,
        {
            automation.DOMAIN: [
                {
                    "trigger": {
                        "platform": "androidtv_remote.turn_on",
                        "entity_id": invalid_entity,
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

    assert "Got error 'invalid_entity_id' when setting up triggers" in caplog.text


@pytest.mark.parametrize(
    ("config", "expected_errors"),
    [
        pytest.param(
            {"platform": "androidtv_remote.turn_on", "entity_id": "bad id"},
            [
                (
                    [0, "entity_id"],
                    "Entity ID bad id is an invalid entity ID at '[0].entity_id'",
                )
            ],
            id="top_level",
        ),
        pytest.param(
            {
                "platform": "androidtv_remote.turn_on",
                "options": {"entity_id": "bad id"},
            },
            [
                (
                    [0, "options", "entity_id"],
                    "Entity ID bad id is an invalid entity ID at '[0].options.entity_id'",
                )
            ],
            id="options",
        ),
    ],
)
async def test_turn_on_trigger_error_paths(
    hass: HomeAssistant,
    config: dict[str, Any],
    expected_errors: list[tuple[list[Any], str]],
) -> None:
    """Test errors are reported where the fields were set."""
    with pytest.raises(probatio.MultipleInvalid) as exc_info:
        await async_validate_trigger_config(hass, [config])

    assert [(err.path, str(err)) for err in exc_info.value.errors] == expected_errors
