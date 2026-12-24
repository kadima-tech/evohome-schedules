"""Constants for the Evohome Schedules integration."""

from datetime import timedelta
from typing import Final

DOMAIN: Final = "evohome_schedules"
EVOHOME_DOMAIN: Final = "evohome"

STORAGE_VERSION: Final = 1

CONF_LOCATION_ID: Final = "location_id"
CONF_SCAN_INTERVAL: Final = "scan_interval"

DEFAULT_SCAN_INTERVAL_MINUTES: Final = 30
MIN_SCAN_INTERVAL_MINUTES: Final = 5
MAX_SCAN_INTERVAL_MINUTES: Final = 180

DEFAULT_SCAN_INTERVAL: Final = timedelta(minutes=DEFAULT_SCAN_INTERVAL_MINUTES)

COMM_TASK_TIMEOUT: Final = 60.0

ATTR_ZONE_ID: Final = "zone_id"
ATTR_ZONE_IDS: Final = "zone_ids"
ATTR_SCHEDULE: Final = "schedule"
ATTR_DAILY_SCHEDULES: Final = "daily_schedules"
ATTR_DAYS: Final = "days"
ATTR_SWITCHPOINTS: Final = "switchpoints"
ATTR_SOURCE_ZONE_ID: Final = "source_zone_id"
ATTR_TARGET_ZONE_IDS: Final = "target_zone_ids"
ATTR_SCHEDULES: Final = "schedules"
ATTR_MATCH_BY: Final = "match_by"

MATCH_BY_ID: Final = "id"
MATCH_BY_NAME: Final = "name"

SERVICE_GET_SCHEDULE: Final = "get_schedule"
SERVICE_SET_SCHEDULE: Final = "set_schedule"
SERVICE_APPLY_DAY_SCHEDULE: Final = "apply_day_schedule"
SERVICE_COPY_ZONE_SCHEDULE: Final = "copy_zone_schedule"
SERVICE_EXPORT_SCHEDULES: Final = "export_schedules"
SERVICE_IMPORT_SCHEDULES: Final = "import_schedules"
SERVICE_REFRESH_SCHEDULES: Final = "refresh_schedules"

DAY_NAMES: Final = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)

# Library / vendor default bounds when a zone does not publish capabilities.
DEFAULT_MIN_HEAT_SETPOINT: Final = 5.0
DEFAULT_MAX_HEAT_SETPOINT: Final = 35.0
DEFAULT_SETPOINT_RESOLUTION: Final = 0.5
DEFAULT_MAX_SWITCHPOINTS: Final = 6

STATUS_OK: Final = "ok"
STATUS_EMPTY: Final = "empty"
STATUS_PARTIAL: Final = "partial"
STATUS_NO_SWITCHPOINTS: Final = "no_switchpoints"
STATUS_ERROR: Final = "error"
