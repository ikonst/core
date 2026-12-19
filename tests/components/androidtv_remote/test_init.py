"""Tests for the Android TV Remote integration."""

from collections.abc import Callable
from unittest.mock import AsyncMock, MagicMock, patch

from androidtvremote2 import CannotConnect, InvalidAuth
import pytest
from pytest_homeassistant.common import MockConfigEntry

from homeassistant.components import automation
from homeassistant.components.androidtv_remote.const import DOMAIN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component


async def test_load_unload_config_entry(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_api: MagicMock
) -> None:
    """Test the Android TV Remote configuration entry loading/unloading."""
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert mock_api.async_connect.call_count == 1
    assert mock_api.keep_reconnecting.call_count == 1

    await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED
    assert mock_api.disconnect.call_count == 1


@pytest.mark.usefixtures("mock_api")
@pytest.mark.parametrize(
    "mac",
    [
        pytest.param("1A:2B:3C:4D:5E:6F", id="uppercase"),
        pytest.param("1a:2b:3c:4d:5e:6f", id="lowercase"),
        pytest.param("1a-2b-3c-4d-5e-6f", id="hyphenated"),
    ],
)
async def test_device_bluetooth_connection(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    mac: str,
) -> None:
    """Test device is registered with a normalized uppercase Bluetooth connection."""
    config_entry = MockConfigEntry(
        title="My Android TV",
        domain=DOMAIN,
        data={"host": "1.2.3.4", "name": "My Android TV", "mac": mac},
        unique_id="1a:2b:3c:4d:5e:6f",
        minor_version=2,
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.LOADED
    device = device_registry.async_get_device_by_identifier(
        identifier=(DOMAIN, "1a:2b:3c:4d:5e:6f"),
        config_entry_id=config_entry.entry_id,
    )
    assert device is not None
    assert device.connections == {(dr.CONNECTION_BLUETOOTH, "1A:2B:3C:4D:5E:6F")}


@pytest.mark.usefixtures("mock_setup_entry")
@pytest.mark.parametrize(
    ("existing_connections", "expected_connections"),
    [
        pytest.param(
            {(dr.CONNECTION_NETWORK_MAC, "1a:2b:3c:4d:5e:6f")},
            {(dr.CONNECTION_BLUETOOTH, "1A:2B:3C:4D:5E:6F")},
            id="replaces_network_mac",
        ),
        pytest.param(
            {
                (dr.CONNECTION_NETWORK_MAC, "1a:2b:3c:4d:5e:6f"),
                (dr.CONNECTION_NETWORK_MAC, "aa:bb:cc:dd:ee:ff"),
            },
            {
                (dr.CONNECTION_BLUETOOTH, "1A:2B:3C:4D:5E:6F"),
                (dr.CONNECTION_NETWORK_MAC, "aa:bb:cc:dd:ee:ff"),
            },
            id="preserves_other_connections",
        ),
        pytest.param(
            set(),
            set(),
            id="no_existing_network_mac",
        ),
    ],
)
async def test_migrate_bluetooth_connection(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    existing_connections: set[tuple[str, str]],
    expected_connections: set[tuple[str, str]],
) -> None:
    """Test migrating a Bluetooth MAC stored as a network MAC connection."""
    config_entry = MockConfigEntry(
        title="My Android TV",
        domain=DOMAIN,
        data={"host": "1.2.3.4", "name": "My Android TV", "mac": "1A:2B:3C:4D:5E:6F"},
        unique_id="1a:2b:3c:4d:5e:6f",
        minor_version=1,
    )
    config_entry.add_to_hass(hass)

    existing_device = device_registry.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={(DOMAIN, "1a:2b:3c:4d:5e:6f")},
        connections=existing_connections,
    )

    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.LOADED
    assert config_entry.minor_version == 2
    devices = dr.async_entries_for_config_entry(device_registry, config_entry.entry_id)
    assert len(devices) == 1
    assert devices[0].id == existing_device.id
    assert devices[0].connections == expected_connections


async def test_migrate_bluetooth_connection_when_device_offline(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    mock_api: MagicMock,
) -> None:
    """Test device connection migration runs even if setup cannot connect."""
    mock_api.async_connect = AsyncMock(side_effect=CannotConnect())

    config_entry = MockConfigEntry(
        title="My Android TV",
        domain=DOMAIN,
        data={"host": "1.2.3.4", "name": "My Android TV", "mac": "1A:2B:3C:4D:5E:6F"},
        unique_id="1a:2b:3c:4d:5e:6f",
        minor_version=1,
    )
    config_entry.add_to_hass(hass)

    existing_device = device_registry.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={(DOMAIN, "1a:2b:3c:4d:5e:6f")},
        connections={(dr.CONNECTION_NETWORK_MAC, "1a:2b:3c:4d:5e:6f")},
    )

    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert config_entry.minor_version == 2
    migrated_device = device_registry.async_get_device_by_identifier(
        identifier=(DOMAIN, "1a:2b:3c:4d:5e:6f"),
        config_entry_id=config_entry.entry_id,
    )
    assert migrated_device is not None
    assert migrated_device.id == existing_device.id
    assert migrated_device.connections == {
        (dr.CONNECTION_BLUETOOTH, "1A:2B:3C:4D:5E:6F")
    }


async def test_config_entry_not_ready(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_api: MagicMock
) -> None:
    """Test the Android TV Remote configuration entry not ready."""
    mock_api.async_connect = AsyncMock(side_effect=CannotConnect())

    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY
    assert mock_api.async_connect.call_count == 1
    assert mock_api.keep_reconnecting.call_count == 0


async def test_config_entry_reauth_at_setup(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_api: MagicMock
) -> None:
    """Test the Android TV Remote configuration entry needs reauth at setup."""
    mock_api.async_connect = AsyncMock(side_effect=InvalidAuth())

    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.SETUP_ERROR
    assert any(mock_config_entry.async_get_active_flows(hass, {"reauth"}))
    assert mock_api.async_connect.call_count == 1
    assert mock_api.keep_reconnecting.call_count == 0


async def test_config_entry_reauth_while_reconnecting(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_api: MagicMock
) -> None:
    """Test the Android TV Remote config entry needs reauth.

    Occurs while reconnecting.
    """
    invalid_auth_callback: Callable | None = None

    def mocked_keep_reconnecting(callback: Callable):
        nonlocal invalid_auth_callback
        invalid_auth_callback = callback

    mock_api.keep_reconnecting.side_effect = mocked_keep_reconnecting

    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert not any(mock_config_entry.async_get_active_flows(hass, {"reauth"}))
    assert mock_api.async_connect.call_count == 1
    assert mock_api.keep_reconnecting.call_count == 1

    assert invalid_auth_callback is not None
    invalid_auth_callback()
    await hass.async_block_till_done()
    assert any(mock_config_entry.async_get_active_flows(hass, {"reauth"}))


async def test_disconnect_on_stop(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_api: MagicMock
) -> None:
    """Test we close the connection with the Android TV when Home Assistants stops."""
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert mock_api.async_connect.call_count == 1
    assert mock_api.keep_reconnecting.call_count == 1

    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()

    assert mock_api.disconnect.call_count == 1


async def test_offline_setup_reloads_on_turn_on_trigger_and_reconnects(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    mock_config_entry: MockConfigEntry,
    mock_api: MagicMock,
) -> None:
    """Test an offline entry in SETUP_RETRY loads once a turn_on trigger attaches and reconnects on turn_on."""
    mock_api.async_connect = AsyncMock(side_effect=CannotConnect())
    mock_api.device_info = None
    mock_api.is_on = None
    mock_api.current_app = None
    mock_api.volume_info = None

    mock_config_entry.add_to_hass(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=mock_config_entry.entry_id,
        identifiers={(DOMAIN, "1a:2b:3c:4d:5e:6f")},
        name="My Android TV",
    )

    # Without a turn_on trigger, offline setup stays in SETUP_RETRY.
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY

    # Attaching a turn_on automation reloads the SETUP_RETRY entry offline.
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
                    "action": {"service": "test.automation"},
                }
            ]
        },
    )
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert hass.states.is_state("media_player.my_android_tv", STATE_OFF)
    assert hass.states.is_state("remote.my_android_tv", STATE_OFF)
    assert mock_api.keep_reconnecting.call_count == 0

    # TV wakes up after turn_on; retry_connect wakes the background task immediately.
    def _connect_ok() -> None:
        mock_api.device_info = {
            "manufacturer": "TCL",
            "model": "Smart TV Pro",
        }
        mock_api.is_on = True

    mock_api.async_connect = AsyncMock(side_effect=_connect_ok)

    with patch("homeassistant.components.androidtv_remote.INITIAL_RECONNECT_DELAY", 60):
        await hass.services.async_call(
            "media_player",
            "turn_on",
            {"entity_id": "media_player.my_android_tv"},
            blocking=True,
        )
        await hass.async_block_till_done()

    assert hass.states.is_state("media_player.my_android_tv", STATE_ON)
    assert hass.states.is_state("remote.my_android_tv", STATE_ON)
    assert mock_api.keep_reconnecting.call_count == 1
    updated_device = device_registry.async_get(device.id)
    assert updated_device is not None
    assert updated_device.manufacturer == "TCL"
    assert updated_device.model == "Smart TV Pro"


async def test_offline_initial_connect_retries_and_reauth(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    mock_config_entry: MockConfigEntry,
    mock_api: MagicMock,
) -> None:
    """Test background initial connect retries on CannotConnect and triggers reauth on InvalidAuth."""
    mock_api.async_connect = AsyncMock(
        side_effect=[CannotConnect(), CannotConnect(), InvalidAuth()]
    )
    mock_api.device_info = None
    mock_api.is_on = None
    mock_api.current_app = None
    mock_api.volume_info = None

    mock_config_entry.add_to_hass(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=mock_config_entry.entry_id,
        identifiers={(DOMAIN, "1a:2b:3c:4d:5e:6f")},
        name="My Android TV",
    )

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
                    "action": {"service": "test.automation"},
                }
            ]
        },
    )

    with patch(
        "homeassistant.components.androidtv_remote.INITIAL_RECONNECT_DELAY", 0.01
    ):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert mock_api.async_connect.call_count == 3
    assert any(mock_config_entry.async_get_active_flows(hass, {"reauth"}))
