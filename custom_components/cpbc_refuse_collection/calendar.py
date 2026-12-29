import logging
from datetime import datetime

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, config_entry, async_add_entities):
    """Set up the CPBC Refuse Collection Calendar component."""
    coordinator = hass.data[DOMAIN][config_entry.entry_id]["coordinator"]
    async_add_entities([CpbcRefuseCollectionCalendar(coordinator)], True)


class CpbcRefuseCollectionCalendar(CalendarEntity, CoordinatorEntity):
    """A calendar entity for CPBC Refuse Collection."""

    def __init__(self, coordinator):
        """Initialize the calendar."""
        super().__init__(coordinator)
        self._name = "Castle Point Refuse Collection Calendar"
        self._unique_id = "cpbc_refuse_collection_unique_id"
        self._event = None

    @property
    def name(self) -> str:
        """Return the name of the calendar entity."""
        return self._name

    @property
    def unique_id(self) -> str:
        """Return a unique ID for the calendar entity."""
        return self._unique_id

    async def async_added_to_hass(self):
        """When entity is added to Home Assistant."""
        await super().async_added_to_hass()
        self.coordinator.async_add_listener(self._handle_coordinator_update)

    def _handle_coordinator_update(self):
        """Handle updated data from the coordinator."""
        self.async_write_ha_state()

    @property
    def event(self) -> CalendarEvent | None:
        """Return the next upcoming event."""
        next_event = self._next_event()
        if next_event is None:
            return None
        return self._to_calendar_event(next_event)

    async def async_get_events(self, hass, start_date, end_date):
        """Return calendar events within a datetime range."""
        events = []
        for event_data in self.coordinator.data.get("events", []):
            event_start = self._get_datetime(event_data["start"])
            event_end = self._get_datetime(event_data["end"])
            if event_start and event_end and event_end > start_date and event_start < end_date:
                events.append(self._to_calendar_event(event_data))
        return events

    def _next_event(self):
        if not self.coordinator.data:
            return None
        now = dt_util.now()
        upcoming = None
        for event in self.coordinator.data.get("events", []):
            end_time = self._get_datetime(event["end"])
            start_time = self._get_datetime(event["start"])
            if not end_time or not start_time or end_time < now:
                continue
            if upcoming is None or start_time < self._get_datetime(upcoming["start"]):
                upcoming = event
        return upcoming

    def _to_calendar_event(self, event_data):
        return CalendarEvent(
            summary=event_data["summary"],
            start=self._get_datetime(event_data["start"]),
            end=self._get_datetime(event_data["end"]),
            location=event_data.get("location", ""),
            description=event_data.get("description", ""),
        )

    def _get_datetime(self, time_str):
        """Convert an ISO time string to a timezone-aware local datetime."""
        try:
            parsed = datetime.fromisoformat(time_str.replace("Z", "+00:00"))
        except ValueError as err:
            _LOGGER.error("Error parsing date string: %s - %s", time_str, err)
            return None
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=dt_util.get_default_time_zone())
        return dt_util.as_local(parsed)
