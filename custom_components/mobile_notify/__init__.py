"""Mobile Notify: one UI-friendly action for Home Assistant companion app notifications."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.typing import ConfigType

from .const import CLEANUP_INTERVAL, DOMAIN
from .services import async_setup_services
from .snapshot import SnapshotStore

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions and the snapshot view."""
    store = SnapshotStore(hass)
    store.async_register_view()
    hass.data[DOMAIN] = store
    async_setup_services(hass, store)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Start periodic removal of old snapshots."""
    store: SnapshotStore = hass.data[DOMAIN]
    await store.async_cleanup()
    entry.async_on_unload(
        async_track_time_interval(hass, store.async_cleanup, CLEANUP_INTERVAL)
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload the config entry (the actions stay registered, see action-setup)."""
    return True
