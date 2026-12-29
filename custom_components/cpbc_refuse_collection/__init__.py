import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .calendar import CpbcRefuseCollectionCalendar
from .common import fetch_collection_events, fetch_road_names_and_ids
from .const import DOMAIN
from .sensor import CpbcRefuseCollectionSensor

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["calendar", "sensor"]


async def async_setup(hass: HomeAssistant, config: dict):
    """Set up the CPBC Refuse Collection component."""
    hass.data.setdefault(DOMAIN, {})
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Set up CPBC Refuse Collection from a config entry."""
    road_id = entry.data.get("road_id")
    if not road_id:
        _LOGGER.error("No road_id found in config entry")
        return False

    coordinator = CpbcRefuseCollectionCalendarDataCoordinator(hass, road_id)
    await coordinator.async_config_entry_first_refresh()

    hass.data[DOMAIN][entry.entry_id] = {
        "coordinator": coordinator,
        "calendar": CpbcRefuseCollectionCalendar(coordinator),
        "sensor": CpbcRefuseCollectionSensor(coordinator),
    }

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok


class CpbcRefuseCollectionCalendarDataCoordinator(DataUpdateCoordinator):
    """Fetch collection dates for one street from the council site."""

    def __init__(self, hass, road_id):
        """Initialize."""
        self.road_id = road_id
        super().__init__(
            hass,
            _LOGGER,
            name="Castle Point Borough Council Refuse Collection Calendar",
            update_method=self._async_update_data,
            update_interval=timedelta(hours=12),
        )

    async def _async_update_data(self):
        """Fetch the current and next month of collections."""
        session = async_get_clientsession(self.hass)
        try:
            events = await fetch_collection_events(self.road_id, session)
        except Exception as err:
            raise UpdateFailed(f"Error fetching road {self.road_id}: {err}") from err

        if not events:
            raise UpdateFailed(f"No collection dates found for road {self.road_id}")

        _LOGGER.debug("Fetched %s collection events for road %s", len(events), self.road_id)
        return {"events": events}

    async def _fetch_road_names_and_ids(self):
        return await fetch_road_names_and_ids(async_get_clientsession(self.hass))
