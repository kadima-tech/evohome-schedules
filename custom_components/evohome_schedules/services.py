"""Home Assistant actions for Evohome weekly schedules."""

from __future__ import annotations

from typing import Any, cast

import probatio
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er

from .const import (
    ATTR_DAYS,
    ATTR_MATCH_BY,
    ATTR_SCHEDULE,
    ATTR_SCHEDULES,
    ATTR_SOURCE_ZONE_ID,
    ATTR_SWITCHPOINTS,
    ATTR_TARGET_ZONE_IDS,
    ATTR_ZONE_ID,
    ATTR_ZONE_IDS,
    DOMAIN,
    EVOHOME_DOMAIN,
    MATCH_BY_ID,
    MATCH_BY_NAME,
    SERVICE_APPLY_DAY_SCHEDULE,
    SERVICE_COPY_ZONE_SCHEDULE,
    SERVICE_EXPORT_SCHEDULES,
    SERVICE_GET_SCHEDULE,
    SERVICE_IMPORT_SCHEDULES,
    SERVICE_REFRESH_SCHEDULES,
    SERVICE_SET_SCHEDULE,
)
from .coordinator import EvohomeSchedulesCoordinator
from .schedule import ScheduleValidationError, extract_daily_schedules

ZONE_TARGET_SCHEMA = {
    **cv.TARGET_SERVICE_FIELDS,
    probatio.Optional(ATTR_ZONE_ID): cv.string,
    probatio.Optional(ATTR_ZONE_IDS): probatio.All(cv.ensure_list, [cv.string]),
}


def _loaded_coordinators(hass: HomeAssistant) -> list[EvohomeSchedulesCoordinator]:
    coordinators: list[EvohomeSchedulesCoordinator] = []
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.runtime_data is not None:
            coordinators.append(entry.runtime_data)
    if not coordinators:
        raise ServiceValidationError("Evohome Schedules is not configured")
    return coordinators


def _coordinator_for_zone(
    hass: HomeAssistant, zone_id: str
) -> EvohomeSchedulesCoordinator:
    for coordinator in _loaded_coordinators(hass):
        if coordinator.data and zone_id in coordinator.data:
            return coordinator
    raise ServiceValidationError(f"Unknown zone id: {zone_id}")


def _ids_from_entities(hass: HomeAssistant, entity_ids: list[str]) -> list[str]:
    registry = er.async_get(hass)
    zone_ids: list[str] = []
    for entity_id in entity_ids:
        state = hass.states.get(entity_id)
        entry = registry.async_get(entity_id)
        zone_id: str | None = None
        if state is not None:
            zone_id = state.attributes.get("zone_id")
        if zone_id is None and entry is not None:
            unique_id = entry.unique_id
            if entry.platform == DOMAIN and unique_id:
                # {entry_id}_{zone_id}_schedule / _refresh
                if unique_id.endswith("_schedule"):
                    zone_id = unique_id[: -len("_schedule")].split("_", 1)[-1]
                elif unique_id.endswith("_refresh") and not unique_id.endswith("_hub"):
                    zone_id = unique_id[: -len("_refresh")].split("_", 1)[-1]
            elif entry.platform == EVOHOME_DOMAIN and unique_id:
                zone_id = unique_id[:-1] if unique_id.endswith("z") else unique_id
        if zone_id is None:
            raise ServiceValidationError(
                f"Cannot resolve a zone from entity {entity_id}"
            )
        zone_ids.append(str(zone_id))
    return zone_ids


def _resolve_zone_ids(hass: HomeAssistant, call: ServiceCall) -> list[str]:
    zone_ids: list[str] = []
    if ATTR_ZONE_ID in call.data:
        zone_ids.append(str(call.data[ATTR_ZONE_ID]))
    if ATTR_ZONE_IDS in call.data:
        zone_ids.extend(str(item) for item in call.data[ATTR_ZONE_IDS])
    entity_ids: list[str] = []
    if "entity_id" in call.data:
        raw_entities = call.data["entity_id"]
        if isinstance(raw_entities, str):
            entity_ids.append(raw_entities)
        else:
            entity_ids.extend(raw_entities)
    if entity_ids:
        zone_ids.extend(_ids_from_entities(hass, entity_ids))
    # Deduplicate while preserving order
    seen: set[str] = set()
    resolved: list[str] = []
    for zone_id in zone_ids:
        coordinator = None
        try:
            coordinator = _coordinator_for_zone(hass, zone_id)
        except ServiceValidationError:
            # Allow resolving by zone name
            for candidate in _loaded_coordinators(hass):
                child = candidate.child_by_name(zone_id)
                if child is not None:
                    zone_id = child.id
                    coordinator = candidate
                    break
        if coordinator is None:
            raise ServiceValidationError(f"Unknown zone: {zone_id}")
        if zone_id not in seen:
            seen.add(zone_id)
            resolved.append(zone_id)
    if not resolved:
        raise ServiceValidationError(
            "Provide zone_id, zone_ids, or target a schedule/climate entity"
        )
    return resolved


def _zone_payload(
    coordinator: EvohomeSchedulesCoordinator, zone_id: str
) -> dict[str, Any]:
    zone = coordinator.get_zone(zone_id)
    return {
        "zone_id": zone.zone_id,
        "name": zone.name,
        "is_dhw": zone.is_dhw,
        "status": zone.status,
        "dailySchedules": zone.daily_schedules,
        "this_switchpoint": zone.this_switchpoint,
        "next_switchpoint": zone.next_switchpoint,
    }


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register Evohome Schedules actions."""

    async def get_schedule(call: ServiceCall) -> ServiceResponse:
        zone_ids = _resolve_zone_ids(hass, call)
        if len(zone_ids) != 1:
            raise ServiceValidationError("get_schedule accepts a single zone")
        coordinator = _coordinator_for_zone(hass, zone_ids[0])
        # Refresh this zone so the response is current
        try:
            await coordinator.async_refresh_zone(zone_ids[0])
        except HomeAssistantError:
            raise
        return cast(ServiceResponse, _zone_payload(coordinator, zone_ids[0]))

    async def set_schedule(call: ServiceCall) -> ServiceResponse:
        zone_ids = _resolve_zone_ids(hass, call)
        payload = call.data.get(ATTR_SCHEDULE, call.data)
        results = []
        for zone_id in zone_ids:
            coordinator = _coordinator_for_zone(hass, zone_id)
            try:
                daily = coordinator.normalize_for_zone(zone_id, payload)
            except ScheduleValidationError as err:
                raise ServiceValidationError(str(err)) from err
            zone = await coordinator.async_set_zone_schedule(zone_id, daily)
            results.append(_zone_payload(coordinator, zone.zone_id))
        return cast(ServiceResponse, {"zones": results})

    async def apply_day_schedule(call: ServiceCall) -> ServiceResponse:
        zone_ids = _resolve_zone_ids(hass, call)
        days = call.data[ATTR_DAYS]
        switchpoints = call.data[ATTR_SWITCHPOINTS]
        results = []
        for zone_id in zone_ids:
            coordinator = _coordinator_for_zone(hass, zone_id)
            # GET latest so Resideo-app edits to other days are preserved
            await coordinator.async_refresh_zone(zone_id)
            try:
                merged = coordinator.merge_days_for_zone(zone_id, days, switchpoints)
            except ScheduleValidationError as err:
                raise ServiceValidationError(str(err)) from err
            await coordinator.async_set_zone_schedule(zone_id, merged)
            results.append(_zone_payload(coordinator, zone_id))
        return cast(ServiceResponse, {"zones": results})

    async def copy_zone_schedule(call: ServiceCall) -> ServiceResponse:
        source = str(call.data[ATTR_SOURCE_ZONE_ID])
        # Allow source as name
        try:
            coordinator = _coordinator_for_zone(hass, source)
        except ServiceValidationError:
            coordinator = None
            for candidate in _loaded_coordinators(hass):
                child = candidate.child_by_name(source)
                if child is not None:
                    source = child.id
                    coordinator = candidate
                    break
            if coordinator is None:
                raise ServiceValidationError(f"Unknown source zone: {source}") from None
        assert coordinator is not None
        await coordinator.async_refresh_zone(source)
        source_zone = coordinator.get_zone(source)
        targets = [str(item) for item in call.data[ATTR_TARGET_ZONE_IDS]]
        results = []
        for target in targets:
            target_id = target
            try:
                target_coord = _coordinator_for_zone(hass, target_id)
            except ServiceValidationError:
                child = coordinator.child_by_name(target)
                if child is None:
                    raise ServiceValidationError(
                        f"Unknown target zone: {target}"
                    ) from None
                target_id = child.id
                target_coord = coordinator
            if target_coord.get_zone(target_id).is_dhw != source_zone.is_dhw:
                raise ServiceValidationError(
                    "Cannot copy between a heating zone and DHW"
                )
            daily = coordinator.normalize_for_zone(
                target_id, source_zone.daily_schedules
            )
            await target_coord.async_set_zone_schedule(target_id, daily)
            results.append(_zone_payload(target_coord, target_id))
        return cast(ServiceResponse, {"zones": results})

    async def export_schedules(call: ServiceCall) -> ServiceResponse:
        schedules = []
        for coordinator in _loaded_coordinators(hass):
            await coordinator.async_refresh()
            for zone in (coordinator.data or {}).values():
                schedules.append(zone.as_export())
        return cast(ServiceResponse, {"schedules": schedules})

    async def import_schedules(call: ServiceCall) -> ServiceResponse:
        match_by = call.data.get(ATTR_MATCH_BY, MATCH_BY_ID)
        raw_schedules = call.data[ATTR_SCHEDULES]
        if not isinstance(raw_schedules, list):
            raise ServiceValidationError("schedules must be a list")
        restored: list[str] = []
        skipped: list[dict[str, Any]] = []
        for item in raw_schedules:
            if not isinstance(item, dict):
                raise ServiceValidationError("Each imported schedule must be an object")
            zone_id = (
                item.get("zoneId")
                or item.get("zone_id")
                or item.get("dhwId")
                or item.get("dhw_id")
            )
            name = item.get("name")
            coordinator = None
            target_id = None
            if match_by == MATCH_BY_NAME:
                if not name:
                    skipped.append({"reason": "missing_name", "schedule": item})
                    continue
                for candidate in _loaded_coordinators(hass):
                    child = candidate.child_by_name(str(name))
                    if child is not None:
                        coordinator = candidate
                        target_id = child.id
                        break
            else:
                if not zone_id:
                    skipped.append({"reason": "missing_id", "schedule": item})
                    continue
                try:
                    coordinator = _coordinator_for_zone(hass, str(zone_id))
                    target_id = str(zone_id)
                except ServiceValidationError:
                    coordinator = None
            if coordinator is None or target_id is None:
                skipped.append(
                    {
                        "reason": "unmatched",
                        "zone_id": None if zone_id is None else str(zone_id),
                        "name": None if name is None else str(name),
                    }
                )
                continue
            try:
                daily = coordinator.normalize_for_zone(
                    target_id, extract_daily_schedules(item)
                )
            except ScheduleValidationError as err:
                raise ServiceValidationError(str(err)) from err
            await coordinator.async_set_zone_schedule(target_id, daily)
            restored.append(target_id)
        if not restored:
            raise ServiceValidationError("No imported schedules matched a zone")
        return cast(ServiceResponse, {"restored": restored, "skipped": skipped})

    async def refresh_schedules(call: ServiceCall) -> None:
        for coordinator in _loaded_coordinators(hass):
            await coordinator.async_refresh()

    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_SCHEDULE,
        get_schedule,
        schema=probatio.Schema(ZONE_TARGET_SCHEMA),
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_SCHEDULE,
        set_schedule,
        schema=probatio.Schema(
            {
                **ZONE_TARGET_SCHEMA,
                probatio.Required(ATTR_SCHEDULE): probatio.Any(dict, list),
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_APPLY_DAY_SCHEDULE,
        apply_day_schedule,
        schema=probatio.Schema(
            {
                **ZONE_TARGET_SCHEMA,
                probatio.Required(ATTR_DAYS): probatio.All(
                    cv.ensure_list, [probatio.Any(str, int)]
                ),
                probatio.Required(ATTR_SWITCHPOINTS): list,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_COPY_ZONE_SCHEDULE,
        copy_zone_schedule,
        schema=probatio.Schema(
            {
                probatio.Required(ATTR_SOURCE_ZONE_ID): cv.string,
                probatio.Required(ATTR_TARGET_ZONE_IDS): probatio.All(
                    cv.ensure_list, [cv.string]
                ),
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_EXPORT_SCHEDULES,
        export_schedules,
        schema=probatio.Schema({}),
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_IMPORT_SCHEDULES,
        import_schedules,
        schema=probatio.Schema(
            {
                probatio.Required(ATTR_SCHEDULES): list,
                probatio.Optional(ATTR_MATCH_BY, default=MATCH_BY_ID): probatio.In(
                    [MATCH_BY_ID, MATCH_BY_NAME]
                ),
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_REFRESH_SCHEDULES,
        refresh_schedules,
        schema=probatio.Schema({}),
    )
