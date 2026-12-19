"""The Android TV Remote integration."""

from asyncio import Event as AsyncioEvent, timeout
import logging

from androidtvremote2 import CannotConnect, ConnectionClosed, InvalidAuth

from homeassistant.const import (
    CONF_HOST,
    CONF_MAC,
    CONF_NAME,
    EVENT_HOMEASSISTANT_STOP,
    Platform,
)
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr

from .const import DOMAIN
from .helpers import (
    AndroidTVRemoteConfigEntry,
    AndroidTVRemoteRuntimeData,
    create_api,
    get_enable_ime,
)
from .triggers.turn_on import async_has_turn_on_trigger

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.MEDIA_PLAYER, Platform.REMOTE]

INITIAL_RECONNECT_DELAY = 5.0
MAX_RECONNECT_DELAY = 30.0


async def async_migrate_entry(
    hass: HomeAssistant, entry: AndroidTVRemoteConfigEntry
) -> None:
    """Migrate old entry."""
    _LOGGER.debug(
        "Migrating Android TV Remote config entry from version %s.%s",
        entry.version,
        entry.minor_version,
    )
    if entry.version == 1 and entry.minor_version < 2:
        _migrate_bluetooth_connection(hass, entry)
        hass.config_entries.async_update_entry(entry, minor_version=2)


@callback
def _migrate_bluetooth_connection(
    hass: HomeAssistant, entry: AndroidTVRemoteConfigEntry
) -> None:
    """Migrate Bluetooth MAC previously stored as a network MAC connection."""
    mac = entry.data[CONF_MAC]
    dev_reg = dr.async_get(hass)
    old_connection = (dr.CONNECTION_NETWORK_MAC, dr.format_mac(mac))
    new_connection = (dr.CONNECTION_BLUETOOTH, dr.format_mac(mac).upper())
    for device in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
        if old_connection in device.connections:
            dev_reg.async_update_device(
                device.id,
                new_connections=(device.connections - {old_connection})
                | {new_connection},
            )


async def async_setup_entry(
    hass: HomeAssistant, entry: AndroidTVRemoteConfigEntry
) -> None:
    """Set up Android TV Remote from a config entry."""
    _LOGGER.debug("async_setup_entry: %s", entry.data)
    api = create_api(hass, entry.data[CONF_HOST], get_enable_ime(entry))

    is_initially_connected = True
    try:
        async with timeout(5.0):
            await api.async_connect()
    except InvalidAuth as exc:
        # The Android TV is hard reset or the certificate and key files were deleted.
        raise ConfigEntryAuthFailed from exc
    except (CannotConnect, ConnectionClosed, TimeoutError) as exc:
        dev_reg = dr.async_get(hass)
        device = (
            dev_reg.async_get_device_by_identifier(
                (DOMAIN, entry.unique_id), entry.entry_id
            )
            if entry.unique_id
            else None
        )
        if device is None or not async_has_turn_on_trigger(hass, device.id):
            # The Android TV is network unreachable. Raise exception and
            # let Home Assistant retry later. If device gets a new IP
            # address the zeroconf flow will update the config.
            raise ConfigEntryNotReady from exc
        _LOGGER.debug(
            "Could not connect to %s at %s; loading offline because a turn_on trigger is attached",
            entry.data[CONF_NAME],
            entry.data[CONF_HOST],
        )
        is_initially_connected = False

    def reauth_needed() -> None:
        """Start a reauth flow if Android TV is hard reset while reconnecting."""
        entry.async_start_reauth(hass)

    retry_event = AsyncioEvent()
    runtime_data = AndroidTVRemoteRuntimeData(
        api=api,
        is_available=is_initially_connected,
        retry_connect=None if is_initially_connected else retry_event.set,
    )

    @callback
    def is_available_updated(is_available: bool) -> None:
        _LOGGER.info(
            "%s %s at %s",
            "Reconnected to" if is_available else "Disconnected from",
            entry.data[CONF_NAME],
            entry.data[CONF_HOST],
        )
        runtime_data.set_is_available(is_available)

    api.add_is_available_updated_callback(is_available_updated)

    entry.runtime_data = runtime_data

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    if is_initially_connected:
        # Start a task (canceled in disconnect) to keep reconnecting if device becomes
        # network unreachable. If device gets a new IP address the zeroconf flow will
        # update the config entry data and reload the config entry.
        api.keep_reconnecting(reauth_needed)
    else:

        async def _async_initial_connect() -> None:
            """Keep retrying initial connection until the TV becomes reachable."""
            delay_seconds = INITIAL_RECONNECT_DELAY
            while True:
                try:
                    async with timeout(delay_seconds):
                        await retry_event.wait()
                    retry_event.clear()
                    delay_seconds = INITIAL_RECONNECT_DELAY
                except TimeoutError:
                    delay_seconds = min(2 * delay_seconds, MAX_RECONNECT_DELAY)
                try:
                    async with timeout(5.0):
                        await api.async_connect()
                except InvalidAuth:
                    reauth_needed()
                    return
                except CannotConnect, ConnectionClosed, TimeoutError:
                    _LOGGER.debug(
                        "Couldn't connect to %s at %s; retrying in %s seconds",
                        entry.data[CONF_NAME],
                        entry.data[CONF_HOST],
                        delay_seconds,
                    )
                    continue
                if entry.unique_id and (device_info := api.device_info):
                    dr.async_get(hass).async_get_or_create(
                        config_entry_id=entry.entry_id,
                        identifiers={(DOMAIN, entry.unique_id)},
                        manufacturer=device_info["manufacturer"],
                        model=device_info["model"],
                    )
                runtime_data.clear_retry_connect()
                is_available_updated(True)
                api.keep_reconnecting(reauth_needed)
                return

        entry.async_create_background_task(
            hass,
            _async_initial_connect(),
            f"{DOMAIN} initial connect {entry.entry_id}",
        )

    @callback
    def on_hass_stop(event: Event) -> None:
        """Stop push updates when hass stops."""
        api.disconnect()

    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, on_hass_stop)
    )
    entry.async_on_unload(api.disconnect)


async def async_unload_entry(
    hass: HomeAssistant, entry: AndroidTVRemoteConfigEntry
) -> None:
    """Unload a config entry."""
    _LOGGER.debug("async_unload_entry: %s", entry.data)
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
