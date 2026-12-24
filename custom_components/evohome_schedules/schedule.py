"""Validate, normalize, and summarize Evohome weekly schedules.

The vendor API uses camelCase JSON. ``evohome-async`` 3.4.0 exposes snake_case.
This module accepts either form and stores/returns the vendor camelCase form so
service responses can be copied to/from backups and the Resideo app.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
from datetime import UTC, datetime, time, timedelta, tzinfo
from typing import Any, Final

from .const import (
    DAY_NAMES,
    DEFAULT_MAX_HEAT_SETPOINT,
    DEFAULT_MAX_SWITCHPOINTS,
    DEFAULT_MIN_HEAT_SETPOINT,
    DEFAULT_SETPOINT_RESOLUTION,
    STATUS_EMPTY,
    STATUS_NO_SWITCHPOINTS,
    STATUS_OK,
    STATUS_PARTIAL,
)

_DAY_LOOKUP: Final = {name.lower(): name for name in DAY_NAMES}
_DAY_LOOKUP.update({str(index): name for index, name in enumerate(DAY_NAMES)})

_KEY_ALIASES: Final = {
    "dailyschedules": "dailySchedules",
    "daily_schedules": "dailySchedules",
    "dayofweek": "dayOfWeek",
    "day_of_week": "dayOfWeek",
    "switchpoints": "switchpoints",
    "timeofday": "timeOfDay",
    "time_of_day": "timeOfDay",
    "heatsetpoint": "heatSetpoint",
    "heat_setpoint": "heatSetpoint",
    "dhwstate": "dhwState",
    "dhw_state": "dhwState",
    "zoneid": "zoneId",
    "zone_id": "zoneId",
    "dhwid": "dhwId",
    "dhw_id": "dhwId",
    "name": "name",
}


class ScheduleValidationError(ValueError):
    """Raised when a schedule payload is not valid."""


def _canonical_key(key: str) -> str:
    return _KEY_ALIASES.get(key.replace("-", "_").lower(), key)


def _as_mapping(value: Any, *, what: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ScheduleValidationError(f"{what} must be an object")
    return {_canonical_key(str(key)): item for key, item in value.items()}


def normalize_day_name(value: Any) -> str:
    """Return a canonical English day name."""
    if isinstance(value, bool) or value is None:
        raise ScheduleValidationError(f"Invalid day of week: {value!r}")
    if isinstance(value, int):
        if 0 <= value <= 6:
            return DAY_NAMES[value]
        raise ScheduleValidationError(f"Invalid day of week index: {value}")
    text = str(value).strip()
    if text.isdigit():
        return normalize_day_name(int(text))
    try:
        return _DAY_LOOKUP[text.lower()]
    except KeyError as err:
        raise ScheduleValidationError(f"Invalid day of week: {value!r}") from err


def normalize_time_of_day(value: Any) -> str:
    """Return ``HH:MM:00``. Seconds other than 00 are rejected (vendor schema)."""
    if not isinstance(value, str):
        raise ScheduleValidationError(f"Invalid time of day: {value!r}")
    text = value.strip()
    parts = text.split(":")
    if len(parts) not in (2, 3):
        raise ScheduleValidationError(
            f"Time of day must be HH:MM or HH:MM:SS, got {value!r}"
        )
    try:
        hour = int(parts[0])
        minute = int(parts[1])
        second = int(parts[2]) if len(parts) == 3 else 0
    except ValueError as err:
        raise ScheduleValidationError(f"Invalid time of day: {value!r}") from err
    if not (0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= second <= 59):
        raise ScheduleValidationError(f"Invalid time of day: {value!r}")
    if second != 0:
        raise ScheduleValidationError(
            f"Time of day seconds must be 00 (vendor resolution), got {value!r}"
        )
    return f"{hour:02d}:{minute:02d}:00"


def _normalize_setpoint(
    value: Any,
    *,
    min_temp: float,
    max_temp: float,
    resolution: float,
) -> float:
    try:
        temp = float(value)
    except (TypeError, ValueError) as err:
        raise ScheduleValidationError(f"Invalid heat setpoint: {value!r}") from err
    if temp < min_temp or temp > max_temp:
        raise ScheduleValidationError(
            f"Heat setpoint {temp} is outside {min_temp}–{max_temp}"
        )
    if resolution > 0:
        steps = round(temp / resolution)
        if abs(steps * resolution - temp) > 1e-6:
            raise ScheduleValidationError(
                f"Heat setpoint {temp} is not a multiple of {resolution}"
            )
    return temp


def _normalize_dhw_state(value: Any) -> str:
    text = str(value).strip().lower()
    if text in {"on", "true", "1"}:
        return "On"
    if text in {"off", "false", "0"}:
        return "Off"
    raise ScheduleValidationError(f"Invalid DHW state: {value!r}")


def extract_daily_schedules(payload: Any) -> list[Any]:
    """Return the daily schedule list from a service payload."""
    if payload is None:
        raise ScheduleValidationError("Schedule is required")
    if isinstance(payload, list):
        return payload
    data = _as_mapping(payload, what="Schedule")
    if "dailySchedules" not in data:
        raise ScheduleValidationError(
            "Schedule must be a list of days or an object with dailySchedules"
        )
    days = data["dailySchedules"]
    if days is None:
        return []
    if not isinstance(days, list):
        raise ScheduleValidationError("dailySchedules must be a list")
    return days


def normalize_switchpoints(
    switchpoints: Any,
    *,
    is_dhw: bool,
    min_temp: float = DEFAULT_MIN_HEAT_SETPOINT,
    max_temp: float = DEFAULT_MAX_HEAT_SETPOINT,
    resolution: float = DEFAULT_SETPOINT_RESOLUTION,
    max_switchpoints: int = DEFAULT_MAX_SWITCHPOINTS,
) -> list[dict[str, Any]]:
    """Validate and normalize one day's switchpoints."""
    if switchpoints is None:
        return []
    if not isinstance(switchpoints, list):
        raise ScheduleValidationError("switchpoints must be a list")
    if len(switchpoints) > max_switchpoints:
        raise ScheduleValidationError(
            f"At most {max_switchpoints} switchpoints are allowed per day"
        )

    normalized: list[dict[str, Any]] = []
    seen_times: set[str] = set()
    for raw in switchpoints:
        point = _as_mapping(raw, what="Switchpoint")
        time_of_day = normalize_time_of_day(point.get("timeOfDay"))
        if time_of_day in seen_times:
            raise ScheduleValidationError(
                f"Duplicate switchpoint time {time_of_day} on the same day"
            )
        seen_times.add(time_of_day)
        item: dict[str, Any] = {"timeOfDay": time_of_day}
        if is_dhw:
            if "dhwState" not in point:
                raise ScheduleValidationError("DHW switchpoints require dhwState")
            item["dhwState"] = _normalize_dhw_state(point["dhwState"])
        else:
            if "heatSetpoint" not in point:
                raise ScheduleValidationError(
                    "Heating switchpoints require heatSetpoint"
                )
            item["heatSetpoint"] = _normalize_setpoint(
                point["heatSetpoint"],
                min_temp=min_temp,
                max_temp=max_temp,
                resolution=resolution,
            )
        normalized.append(item)

    normalized.sort(key=lambda item: item["timeOfDay"])
    times = [item["timeOfDay"] for item in normalized]
    if times != sorted(times):
        raise ScheduleValidationError("Switchpoints must be ordered by time of day")
    return normalized


def normalize_daily_schedules(
    payload: Any,
    *,
    is_dhw: bool = False,
    min_temp: float = DEFAULT_MIN_HEAT_SETPOINT,
    max_temp: float = DEFAULT_MAX_HEAT_SETPOINT,
    resolution: float = DEFAULT_SETPOINT_RESOLUTION,
    max_switchpoints: int = DEFAULT_MAX_SWITCHPOINTS,
    require_all_days: bool = False,
) -> list[dict[str, Any]]:
    """Validate a weekly schedule and return vendor camelCase dailySchedules.

    Empty ``dailySchedules`` and omitted days are valid (see HA core #140520).
    Days with an empty switchpoint list are kept as-is.
    """
    days = extract_daily_schedules(payload)
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in days:
        day = _as_mapping(raw, what="Daily schedule")
        if "dayOfWeek" not in day:
            raise ScheduleValidationError("Each daily schedule requires dayOfWeek")
        name = normalize_day_name(day["dayOfWeek"])
        if name in seen:
            raise ScheduleValidationError(f"Duplicate day of week: {name}")
        seen.add(name)
        switchpoints = normalize_switchpoints(
            day.get("switchpoints", []),
            is_dhw=is_dhw,
            min_temp=min_temp,
            max_temp=max_temp,
            resolution=resolution,
            max_switchpoints=max_switchpoints,
        )
        normalized.append({"dayOfWeek": name, "switchpoints": switchpoints})

    if require_all_days:
        missing = [name for name in DAY_NAMES if name not in seen]
        if missing:
            raise ScheduleValidationError(
                "Schedule is missing days: " + ", ".join(missing)
            )

    order = {name: index for index, name in enumerate(DAY_NAMES)}
    normalized.sort(key=lambda day: order[day["dayOfWeek"]])
    return normalized


def daily_schedules_from_library(
    schedule: Sequence[Mapping[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Convert an ``evohome-async`` snake_case schedule to vendor camelCase."""
    if not schedule:
        return []
    converted: list[dict[str, Any]] = []
    for day in schedule:
        converted.append(
            {
                "dayOfWeek": _pascal_day(
                    day.get("day_of_week") or day.get("dayOfWeek")
                ),
                "switchpoints": [
                    _switchpoint_from_library(point)
                    for point in day.get("switchpoints") or []
                ],
            }
        )
    return converted


def daily_schedules_to_library(
    daily_schedules: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Convert vendor camelCase dailySchedules to ``evohome-async`` snake_case."""
    converted: list[dict[str, Any]] = []
    for day in daily_schedules:
        points: list[dict[str, Any]] = []
        for point in day.get("switchpoints") or []:
            item: dict[str, Any] = {
                "time_of_day": point["timeOfDay"],
            }
            if "dhwState" in point:
                item["dhw_state"] = str(point["dhwState"]).lower()
            if "heatSetpoint" in point:
                item["heat_setpoint"] = point["heatSetpoint"]
            points.append(item)
        converted.append(
            {
                "day_of_week": str(day["dayOfWeek"]).lower(),
                "switchpoints": points,
            }
        )
    return converted


def _pascal_day(value: Any) -> str:
    return normalize_day_name(str(value).replace("_", " "))


def _switchpoint_from_library(point: Mapping[str, Any]) -> dict[str, Any]:
    item: dict[str, Any] = {
        "timeOfDay": normalize_time_of_day(
            str(point.get("time_of_day") or point.get("timeOfDay"))
        )
    }
    if "dhw_state" in point or "dhwState" in point:
        item["dhwState"] = _normalize_dhw_state(
            point.get("dhw_state", point.get("dhwState"))
        )
    if "heat_setpoint" in point or "heatSetpoint" in point:
        item["heatSetpoint"] = float(
            point.get("heat_setpoint", point.get("heatSetpoint"))
        )
    return item


def merge_day_schedules(
    current: Sequence[Mapping[str, Any]],
    days: Sequence[Any],
    switchpoints: Any,
    *,
    is_dhw: bool,
    min_temp: float,
    max_temp: float,
    resolution: float,
    max_switchpoints: int,
) -> list[dict[str, Any]]:
    """Replace switchpoints for selected days, leaving every other day intact."""
    if not days:
        raise ScheduleValidationError("At least one day is required")
    selected = [normalize_day_name(day) for day in days]
    if len(set(selected)) != len(selected):
        raise ScheduleValidationError("Duplicate days in apply_day_schedule")
    new_points = normalize_switchpoints(
        switchpoints,
        is_dhw=is_dhw,
        min_temp=min_temp,
        max_temp=max_temp,
        resolution=resolution,
        max_switchpoints=max_switchpoints,
    )
    by_day = {
        day["dayOfWeek"]: deepcopy(dict(day))
        for day in normalize_daily_schedules(
            list(current),
            is_dhw=is_dhw,
            min_temp=min_temp,
            max_temp=max_temp,
            resolution=resolution,
            max_switchpoints=max_switchpoints,
        )
    }
    for name in selected:
        by_day[name] = {"dayOfWeek": name, "switchpoints": deepcopy(new_points)}
    return [by_day[name] for name in DAY_NAMES if name in by_day]


def schedule_status(daily_schedules: Sequence[Mapping[str, Any]]) -> str:
    """Return a coarse status for a (possibly incomplete) weekly schedule."""
    if not daily_schedules:
        return STATUS_EMPTY
    days_with_points = [day for day in daily_schedules if day.get("switchpoints")]
    if not days_with_points:
        return STATUS_NO_SWITCHPOINTS
    present = {day["dayOfWeek"] for day in daily_schedules}
    if present != set(DAY_NAMES):
        return STATUS_PARTIAL
    return STATUS_OK


def _switchpoints_by_day(
    daily_schedules: Sequence[Mapping[str, Any]],
) -> dict[str, list[Mapping[str, Any]]]:
    by_day: dict[str, list[Mapping[str, Any]]] = {name: [] for name in DAY_NAMES}
    for day in daily_schedules:
        try:
            name = normalize_day_name(day.get("dayOfWeek"))
        except ScheduleValidationError:
            continue
        points = list(day.get("switchpoints") or [])
        points.sort(key=lambda item: str(item.get("timeOfDay", "")))
        by_day[name] = points
    return by_day


def find_switchpoints(
    daily_schedules: Sequence[Mapping[str, Any]],
    now: datetime,
    tzinfo: tzinfo | None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Return this/next switchpoints, skipping days that have none.

    Never raises for empty or partial schedules.
    """
    if not daily_schedules:
        return None, None
    by_day = _switchpoints_by_day(daily_schedules)
    if not any(by_day.values()):
        return None, None

    local_now = now.astimezone(tzinfo) if tzinfo is not None else now
    day_index = local_now.weekday()
    time_of_day = local_now.strftime("%H:%M:%S")

    def points(offset: int) -> list[Mapping[str, Any]]:
        return by_day[DAY_NAMES[(day_index + offset) % 7]]

    today = points(0)
    earlier = [sp for sp in today if str(sp.get("timeOfDay")) <= time_of_day]
    if earlier:
        this_sp, this_offset = earlier[-1], 0
    else:
        this_offset = next(offset for offset in range(-1, -8, -1) if points(offset))
        this_sp = points(this_offset)[-1]

    later = [sp for sp in today if str(sp.get("timeOfDay")) > time_of_day]
    if later:
        next_sp, next_offset = later[0], 0
    else:
        next_offset = next(offset for offset in range(1, 8) if points(offset))
        next_sp = points(next_offset)[0]

    return (
        _annotate_switchpoint(this_sp, local_now, this_offset),
        _annotate_switchpoint(next_sp, local_now, next_offset),
    )


def _annotate_switchpoint(
    point: Mapping[str, Any], local_now: datetime, offset: int
) -> dict[str, Any]:
    tod = str(point["timeOfDay"])
    hour, minute, second = (int(part) for part in tod.split(":"))
    start = datetime.combine(
        (local_now + timedelta(days=offset)).date(),
        time(hour, minute, second),
        tzinfo=local_now.tzinfo or UTC,
    )
    annotated = dict(point)
    annotated["from"] = start.isoformat()
    return annotated


def export_zone_schedule(
    *,
    zone_id: str,
    name: str,
    daily_schedules: Sequence[Mapping[str, Any]],
    is_dhw: bool,
) -> dict[str, Any]:
    """Return a JSON-serializable backup object for one zone or DHW."""
    payload: dict[str, Any] = {
        "name": name,
        "dailySchedules": deepcopy(list(daily_schedules)),
    }
    if is_dhw:
        payload["dhwId"] = zone_id
    else:
        payload["zoneId"] = zone_id
    return payload
