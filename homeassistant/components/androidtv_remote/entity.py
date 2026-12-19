"""Base entity for Android TV Remote."""

from typing import Any, override

from androidtvremote2 import ConnectionClosed

from homeassistant.const import CONF_MAC, CONF_NAME
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import (
    CONNECTION_BLUETOOTH,
    DeviceInfo,
    format_mac,
)
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.trigger import PluggableAction

from .const import CONF_APPS, DOMAIN
from .helpers import AndroidTVRemoteConfigEntry
from .triggers.turn_on import async_get_turn_on_trigger


class AndroidTVRemoteBaseEntity(Entity):
    """Android TV Remote Base Entity."""

    _attr_name = None
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, config_entry: AndroidTVRemoteConfigEntry) -> None:
        """Initialize the entity."""
        self._runtime_data = config_entry.runtime_data
        self._api = self._runtime_data.api
        self._api_available = self._runtime_data.is_available
        self._turn_on = PluggableAction(self.async_write_ha_state)
        self._apps: dict[str, Any] = config_entry.options.get(CONF_APPS, {})
        self._attr_unique_id = config_entry.unique_id
        self._attr_is_on = self._api.is_on
        assert config_entry.unique_id
        device_info = DeviceInfo(
            connections={
                (CONNECTION_BLUETOOTH, format_mac(config_entry.data[CONF_MAC]).upper())
            },
            identifiers={(DOMAIN, config_entry.unique_id)},
            name=config_entry.data[CONF_NAME],
        )
        if api_device_info := self._api.device_info:
            device_info.manufacturer = api_device_info["manufacturer"]
            device_info.model = api_device_info["model"]
        self._attr_device_info = device_info

    @property
    @override
    def available(self) -> bool:
        """Return if entity is available."""
        return self._api_available or bool(self._turn_on)

    @callback
    def _is_available_updated(self, is_available: bool) -> None:
        """Update the state when the device is ready or unavailable."""
        self._api_available = is_available
        if is_available and isinstance(self._api.is_on, bool):
            self._attr_is_on = self._api.is_on
        self.async_write_ha_state()

    @callback
    def _is_on_updated(self, is_on: bool) -> None:
        """Update the state when device turns on or off."""
        self._attr_is_on = is_on
        self.async_write_ha_state()

    @override
    async def async_added_to_hass(self) -> None:
        """Register callbacks."""
        self._runtime_data.add_is_available_updated_callback(self._is_available_updated)
        self._api.add_is_on_updated_callback(self._is_on_updated)
        if (entry := self.registry_entry) and entry.device_id:
            self.async_on_remove(
                self._turn_on.async_register(
                    self.hass, async_get_turn_on_trigger(entry.device_id)
                )
            )

    @override
    async def async_will_remove_from_hass(self) -> None:
        """Remove callbacks."""
        self._runtime_data.remove_is_available_updated_callback(
            self._is_available_updated
        )
        self._api.remove_is_on_updated_callback(self._is_on_updated)

    async def _async_turn_on(self) -> None:
        """Turn the Android TV on via pluggable action or POWER key."""
        if not self._api_available and self._turn_on:
            await self._turn_on.async_run(self.hass, self._context)
            self._runtime_data.retry_connect()
            return
        if not self._attr_is_on:
            self._send_key_command("POWER")

    def _send_key_command(self, key_code: str, direction: str = "SHORT") -> None:
        """Send a key press to Android TV.

        This does not block; it buffers the data and arranges
        for it to be sent out asynchronously.
        """
        try:
            self._api.send_key_command(key_code, direction)
        except ConnectionClosed as exc:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="connection_closed"
            ) from exc

    def _send_launch_app_command(self, app_link: str) -> None:
        """Launch an app on Android TV.

        This does not block; it buffers the data and arranges
        for it to be sent out asynchronously.
        """
        try:
            self._api.send_launch_app_command(app_link)
        except ConnectionClosed as exc:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="connection_closed"
            ) from exc
