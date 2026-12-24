# Evohome Schedules

HACS-installable Home Assistant companion integration for Honeywell/Resideo **Evohome** (EU/EMEA Total Connect Comfort) weekly heating schedules.

It sits **beside** Home Assistant's built-in `evohome` integration. It does **not** replace that integration, does not use the `evohome` domain, and does not create `climate.*` entities.

## Why `evohome-async==3.4.0`

Home Assistant **2026.12.2** (and 2026.12.3) pin the built-in Evohome integration to:

```json
"requirements": ["evohome-async==3.4.0"]
```

See `homeassistant/components/evohome/manifest.json` on tag `2026.12.2`. A later bump to 3.5.2 landed on `dev` after those releases.

Home Assistant installs one copy of each requirement. If this custom integration asked for a different `evohome-async` version, setup would conflict with the built-in integration. This repository therefore pins **exactly** `evohome-async==3.4.0` and uses that library's API (`AbstractTokenManager`, `CommTask.wait()`, `Zone.get_schedule()` / `set_schedule()`).

When you upgrade Home Assistant to a release that pins a different `evohome-async` version, this companion's pin must be updated to match.

## Features

- Config flow (email + password). No YAML credentials.
- Reauthentication and a configurable poll interval (default 30 minutes).
- OAuth tokens cached in Home Assistant `.storage` so restarts do not repeat password logins (Honeywell rate-limits authentication).
- Per-zone schedule sensor with the full weekly schedule in attributes, plus refresh buttons.
- Actions: `get_schedule`, `set_schedule`, `apply_day_schedule`, `copy_zone_schedule`, `export_schedules`, `import_schedules`, `refresh_schedules`.
- Zones can be targeted by this integration's sensor/button, a built-in `climate.*` Evohome entity, a raw `zone_id`, or a zone name.
- Empty schedules and omitted days are handled (Home Assistant core issue #140520).
- Writes wait for the vendor `CommTask` and raise a Home Assistant error on failure.

Optional DHW schedule support is included when the location has a hot-water controller.

## HACS custom repository

1. HACS → Integrations → ⋮ → Custom repositories.
2. Add `https://github.com/kadima-tech/evohome-schedules`, category **Integration**.
3. Install **Evohome Schedules**.
4. Restart Home Assistant.


## Manual install

1. Copy `custom_components/evohome_schedules` to `<config>/custom_components/evohome_schedules`.
2. Restart Home Assistant.
3. Settings → Devices & services → Add integration → **Evohome Schedules**.
4. Enter the same Total Connect Comfort email and password used by the built-in Evohome integration.

The built-in `evohome` integration can stay configured. Both integrations keep **separate** token caches.

## Example actions

Get a zone schedule (Developer Tools → Actions, with response data):

```yaml
action: evohome_schedules.get_schedule
data:
  zone_id: "1000001"
```

Target the companion sensor or the existing climate entity:

```yaml
action: evohome_schedules.get_schedule
target:
  entity_id: sensor.living_room_schedule
```

Replace a full weekly schedule:

```yaml
action: evohome_schedules.set_schedule
data:
  zone_id: "1000001"
  schedule:
    dailySchedules:
      - dayOfWeek: Monday
        switchpoints:
          - timeOfDay: "06:30"
            heatSetpoint: 21.0
          - timeOfDay: "22:30"
            heatSetpoint: 15.0
```

Change Tuesday only, leaving other days as they are in the Resideo app:

```yaml
action: evohome_schedules.apply_day_schedule
data:
  zone_ids:
    - "1000001"
    - "1000002"
  days:
    - Tuesday
  switchpoints:
    - timeOfDay: "07:00"
      heatSetpoint: 20.0
    - timeOfDay: "22:00"
      heatSetpoint: 16.0
```

Copy one zone to others:

```yaml
action: evohome_schedules.copy_zone_schedule
data:
  source_zone_id: "1000001"
  target_zone_ids:
    - "1000002"
    - "1000003"
```

## Backup and restore

```yaml
action: evohome_schedules.export_schedules
response_variable: backup
```

```yaml
action: evohome_schedules.import_schedules
data:
  match_by: id  # or name
  schedules: "{{ backup.schedules }}"
```

Store `backup.schedules` from an automation or script if you want an offline copy.

## Minimal Lovelace

```yaml
type: entities
title: Evohome schedules
entities:
  - entity: sensor.living_room_schedule
  - entity: sensor.bedroom_schedule
  - entity: button.living_room_refresh_schedule
  - type: button
    name: Refresh all schedules
    tap_action:
      action: perform-action
      perform_action: evohome_schedules.refresh_schedules
```

Entity IDs depend on your zone names.

## Development

```bash
python3.14 -m venv .venv
source .venv/bin/activate
pip install -e ".[test]"
pytest
ruff check .
mypy custom_components/evohome_schedules
```

Tests mock `evohome-async`; they never use real credentials.
