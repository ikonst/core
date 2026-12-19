"""Helper functions for Android TV Remote integration."""

from collections.abc import Callable

from androidtvremote2 import AndroidTVRemote

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntry
from homeassistant.helpers.storage import STORAGE_DIR

from .const import CONF_ENABLE_IME, CONF_ENABLE_IME_DEFAULT_VALUE, DOMAIN


class AndroidTVRemoteRuntimeData:
    """Runtime data for Android TV Remote."""

    def __init__(
        self,
        api: AndroidTVRemote,
        is_available: bool,
        retry_connect: Callable[[], None] | None = None,
    ) -> None:
        """Initialize runtime data."""
        self.api = api
        self.is_available = is_available
        self._retry_connect = retry_connect
        self._is_available_updated_callbacks: list[Callable[[bool], None]] = []

    @callback
    def add_is_available_updated_callback(self, cb: Callable[[bool], None]) -> None:
        """Add a callback for availability updates."""
        self._is_available_updated_callbacks.append(cb)

    @callback
    def remove_is_available_updated_callback(self, cb: Callable[[bool], None]) -> None:
        """Remove a callback for availability updates."""
        self._is_available_updated_callbacks.remove(cb)

    @callback
    def set_is_available(self, is_available: bool) -> None:
        """Update availability and notify listeners."""
        self.is_available = is_available
        for cb in list(self._is_available_updated_callbacks):
            cb(is_available)

    @callback
    def retry_connect(self) -> None:
        """Request an immediate connection retry if still connecting."""
        if self._retry_connect is not None:
            self._retry_connect()

    @callback
    def clear_retry_connect(self) -> None:
        """Clear the initial-connect retry callback once connected."""
        self._retry_connect = None


AndroidTVRemoteConfigEntry = ConfigEntry[AndroidTVRemoteRuntimeData]


def create_api(hass: HomeAssistant, host: str, enable_ime: bool) -> AndroidTVRemote:
    """Create an AndroidTVRemote instance."""
    return AndroidTVRemote(
        client_name="Home Assistant",
        certfile=hass.config.path(STORAGE_DIR, "androidtv_remote_cert.pem"),
        keyfile=hass.config.path(STORAGE_DIR, "androidtv_remote_key.pem"),
        host=host,
        loop=hass.loop,
        enable_ime=enable_ime,
    )


def get_enable_ime(entry: AndroidTVRemoteConfigEntry) -> bool:
    """Get value of enable_ime option or its default value."""
    return bool(entry.options.get(CONF_ENABLE_IME, CONF_ENABLE_IME_DEFAULT_VALUE))


@callback
def async_get_device_entry_by_device_id(
    hass: HomeAssistant, device_id: str
) -> DeviceEntry:
    """Get Device Entry from Device Registry by device ID.

    Raises ValueError if device ID is invalid.
    """
    device_reg = dr.async_get(hass)
    if (device := device_reg.async_get(device_id, include_child_devices=False)) is None:
        raise ValueError(f"Device {device_id} is not a valid {DOMAIN} device.")

    return device


@callback
def async_get_device_id_from_entity_id(hass: HomeAssistant, entity_id: str) -> str:
    """Get device ID from an entity ID.

    Raises HomeAssistantError if entity or device ID is invalid.
    """
    ent_reg = er.async_get(hass)
    entity_entry = ent_reg.async_get(entity_id)

    if (
        entity_entry is None
        or entity_entry.device_id is None
        or entity_entry.platform != DOMAIN
    ):
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="invalid_entity_id",
            translation_placeholders={"entity_id": entity_id},
        )

    return entity_entry.device_id


@callback
def async_reload_entry_if_retry(hass: HomeAssistant, device_id: str) -> None:
    """Schedule reload if the device's config entry is waiting to retry setup."""
    _, config_entry = dr.async_get_device_and_config_entry_for_domain(
        hass, device_id, domain=DOMAIN
    )
    if config_entry and config_entry.state is ConfigEntryState.SETUP_RETRY:
        hass.config_entries.async_schedule_reload(config_entry.entry_id)
