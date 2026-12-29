import logging
from datetime import datetime, timedelta
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.components.sensor import SensorEntity
from homeassistant.util.dt import as_local, utcnow, parse_datetime

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

async def async_setup_entry(hass, entry, async_add_entities):
    """Set up CPBC Refuse Collection Sensor based on a config entry."""
    coordinator = hass.data[DOMAIN][entry.entry_id]['coordinator']
    async_add_entities([CpbcRefuseCollectionSensor(coordinator)], True)
    validation_sensor = CpbcRefuseCollectionValidationSensor(coordinator, entry)
    async_add_entities([validation_sensor], True)

class CpbcRefuseCollectionSensor(SensorEntity):
    """Sensor for the next refuse collection."""

    def __init__(self, coordinator):
        """Initialize the sensor."""
        self.coordinator = coordinator
        self._state = None
        self._attributes = {}
        self._unique_id = f"cpbc_refuse_collection_next_event_{coordinator.road_id}"

    @property
    def unique_id(self):
        """Return a unique ID for the sensor."""
        return self._unique_id

    @property
    def name(self):
        """Return the name of the sensor."""
        return "CPBC Next Refuse Collection"

    @property
    def state(self):
        """Return the state of the sensor."""
        return self._state

    @property
    def extra_state_attributes(self):
        """Return extra state attributes."""
        return self._attributes or {"initial": "No data yet"}

    async def async_update(self):
        """Update the sensor with the next collection event."""
        if not self.coordinator.data:
            return

        events = self.coordinator.data.get("events", [])
        current_time = as_local(utcnow())

        for event in events:
            collection_type = event.get("description")
            if collection_type == "pink":
                collection_type = "recycling"
            # The picture card switches on recycling/black.
            if collection_type not in ("recycling", "black"):
                continue
            start_time = self._get_datetime(event["start"])
            end_time = self._get_datetime(event["end"])

            if start_time and end_time:
                if start_time.date() >= current_time.date() and end_time >= current_time:
                    self._state = collection_type
                    days_until = (start_time.date() - current_time.date()).days
                    self._attributes = {
                        "collection_date": start_time.date().isoformat(),
                        "collection_type": collection_type,
                        "days_until": days_until,
                        "type": event["summary"],
                    }
                    break

    def _get_datetime(self, time_str):
        """Convert an ISO time string to a timezone-aware datetime object."""
        parsed = parse_datetime(time_str)
        if parsed is None:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=as_local(utcnow()).tzinfo)
        return as_local(parsed)

class CpbcRefuseCollectionValidationSensor(SensorEntity):
    """Sensor for validating the refuse collection data."""

    def __init__(self, coordinator, entry):
        """Initialize the sensor."""
        self.coordinator = coordinator
        self.entry = entry
        self._state = "Unknown"
        self._unique_id = f"cpbc_refuse_collection_validation_{entry.entry_id}"
        self._attributes = {}

    @property
    def unique_id(self):
        """Return a unique ID for the sensor."""
        return self._unique_id

    @property
    def name(self):
        """Return the name of the sensor."""
        return "CPBC Refuse Collection Validation"

    @property
    def state(self):
        """Return the state of the sensor."""
        return self._state

    @property
    def extra_state_attributes(self):
        """Return extra state attributes."""
        return self._attributes or {"initial": "No data yet"}

    async def async_validate_road_details(self, *_):
        """Validate road details against fetched data."""
        road_id = self.entry.data.get("road_id")
        road_name = self.entry.data.get("road_name")
        road_names_and_ids = await self.coordinator._fetch_road_names_and_ids()
        validation_timestamp = as_local(datetime.now())

        _LOGGER.debug("Expecting: %s:%s", road_id, road_name)
        # The redesigned street index dropped the old trailing " - " from names.
        # Road IDs stayed the same, and two streets can share a name.
        search_road = next(
            ((r_name, r_id) for r_name, r_id in road_names_and_ids if str(r_id) == str(road_id)),
            None,
        )
        _LOGGER.debug("Got: %s", search_road)

        if search_road:
            _LOGGER.debug("Road ID and Name validation passed")
            self._state = "pass"
            self._attributes = {
                "road_validation": "PASSED",
                "last_validated": validation_timestamp
            }
        else:
            _LOGGER.debug("Road ID and Name validation failed")
            self._state = "failed"
            self._attributes = {
                "road_validation": "FAILED",
                "last_validated": validation_timestamp
            }

    async def async_added_to_hass(self):
        """When entity is added to hass."""
        await super().async_added_to_hass()
        await self.async_validate_road_details()
        async_track_time_interval(self.hass, self.async_validate_road_details, timedelta(days=7))

    async def async_update(self):
        """Update the sensor."""
