# SolarProject Home Assistant integration

For `solardongle/home_pip.yaml`, set the server to `http://<dongle-ip>:8001`,
enter its `dg-xxxxxx` device ID, and select **PIP inverter only (home_pip.yaml)**.
Telemetry is pushed at the configured PIP polling interval (2 seconds by default);
the fast-data interval may be zero. Cloud MQTT can remain enabled, and a broker
outage does not reboot this local variant.

The PIP profile exposes one PV input, battery, grid/load, energy statistics,
temperature, charge/discharge current limits, Wi-Fi and dongle metadata. Current
limits are converted from deciamps to amps. Invalid grid estimates report unknown.
It creates no BMS or Lux cloud entities. PIP inverter settings and its separate
version-3 energy accounting stream are not supported by the local endpoint.

Connect Home Assistant directly to a `home_senble` dongle or use the existing
`solardongleweb` monitoring endpoint. Updated local firmware exposes 18 inverter
settings over WebSocket: 14 numbers, three selects and one switch. Existing
inverter/BMS sensors remain available. PV today (`pvtd`) is converted from Wh
to kWh by dividing by 1000.

`Ivt PV Power` reports total PV power in W by summing the latest numeric
`pdc1`, `pdc2`, and `pdc3` readings. Missing channels are ignored; the sensor
stays unknown until a channel reports power. With prefix `dg`, its entity ID
is `sensor.dg_ivt_pv_power_lux`.

Each BMS slot (1–3) provides charging power and discharging power sensors in W,
derived from its signed `p` value: positive power is charging and negative power
is discharging. The inactive direction reports zero; both sensors stay unknown
until power arrives. With prefix `dg`, their entity IDs include
`sensor.dg_bms1_charging_power` and `sensor.dg_bms1_discharging_power`.

Each BMS slot also provides read-only switch entities such as
`switch.dg_bms1_charging` and `switch.dg_bms1_discharging`. They mirror the
reported `chg`/`dischg` states, independently of power flow, and stay unknown
until those fields arrive. Home Assistant may display toggles, but turn-on,
turn-off and toggle requests raise a read-only error without sending commands.
The existing charging/discharging binary sensors remain available.

Version `1.2.3` corrects inverter/BMS temperatures to match the webapp: MOS
(`power tube temperature`) uses raw `t0`, and probes 1–4 use `t1`, `t2`, `t4`,
and `t5`, all scaled by 0.1. Raw `t3` is ignored because it can duplicate MOS.
Existing sensor names and IDs are preserved; obsolete probe-5 entities are
disabled while retaining their registry records and history. Previously recorded
incorrect readings are not rewritten. The MQ profile retains its native mapping.
Unused probes still display the reported zero, as in the webapp; this is not
automatic sensor-presence detection. Restart HA after installing the update.

Entity names match `solardongle/home_senjkha.yaml` wherever a corresponding
entity exists, including inherited BMS definitions (for example, `Ivt PV Today
Lux`, `bms1 total voltage`, and `Ivt Work Mode`). Entity IDs use the configured sensor
prefix followed by the entity name, normalized by Home Assistant. For example,
device `dg-9d8740` with prefix `dg` creates `sensor.dg_bms1_cell_voltage_2`.
The prefix applies to sensors, binary sensors, and inverter controls. An empty
prefix uses the device ID, producing `sensor.dg_9d8740_bms1_cell_voltage_2`.
Firmware-defined entity names remain unchanged; newer Home Assistant versions
can include the device name in their rendered friendly names. Version `1.1.3`
supplies complete entity ID suggestions so HA 2026.10 does not also prepend the
device name to newly created IDs.

On setup or after a prefix change, recognizable generated IDs are migrated in
place, including older IDs with the device name and IDs without a prefix.
Existing registry records, custom entity IDs, custom names and entity settings
are preserved; prefix-based unique IDs are updated in place. Ambiguous IDs are
left unchanged. Occupied migration targets are skipped and logged. New entities
use Home Assistant's usual numeric suffix when their requested entity ID is busy.
After migration, update dashboard and automation references that use renamed
entity IDs. Renaming registry records does not rewrite those references or
guarantee that recorder history under an old entity ID is moved.

## Configure

For HACS installation, follow the [repository installation guide](../../README.md#install-with-hacs).
For manual installation:

Copy `custom_components/solarproject` into HA's `config/custom_components/`,
restart HA, and add **solarbox.uk devices** under Settings → Devices & Services.
Enter the existing Device ID (`dg-xxxxxx`) and Server URL:

- Local monitoring and inverter controls: `http://<dongle-ip>:8001`.
- Cloud monitoring: the existing server URL, such as `https://ivbms.solarbox.uk`.

HA connects to `/ws/<deviceId>`. Reserve the dongle's LAN IP. Add one integration
entry per dongle and choose distinct prefixes for different dongles. Selection
is manual, with no automatic cloud fallback. Local WS has no
authentication and supports two clients; use it on a trusted LAN.

Both the updated firmware and updated integration are needed for controls.
Older local firmware and cloud endpoints without the versioned settings catalog
continue to provide monitoring. This interface does not implement cloud writes,
BMS configuration, Wi-Fi settings, Bluetooth configuration, restart or updates.

## Inverter controls

The active `ctl_*` definitions from `solardongle/home_senjkha.yaml` are shared
through `platform/sve_home_controls.yaml`. Their names, icons, units, limits,
steps and select options determine the local catalog. Commented controls are
excluded. Firmware owns all register addresses, select mappings and conversion
between displayed units and raw register values.

Controls include work mode, battery type, capacity mode, grid charge, battery
capacity, power/current limits, SOC limits and charge/discharge voltages.
`Ivt EOD Voltage` deliberately retains the reference name and its existing SOC
register with `%` units. New unique IDs use the existing prefix plus the stable
`ctl_*` key, independent of the display name.

HA services (`number.set_value`, `select.select_option`, `switch.turn_on/off`)
wait up to ten seconds for firmware acceptance. Acceptance means validation
passed and the command entered the inverter write queue. It does not confirm a
physical setting change. Displayed values update only from inverter readback,
never optimistically from a request or acceptance result. Configuration refresh
runs on local connection, every 60 seconds, and after an acknowledged write.
Readback can differ from the requested value if the inverter rejects or adjusts
it, or another controller changes it.

Rejected, disconnected and timed-out commands raise an HA service error. The
dongle limits outstanding local commands across both clients to eight and
rejects excess work as busy. Closing a session drops its unexecuted local
commands. Neither endpoint retries or replays writes after reconnect. A timeout
can occur after acceptance if the result is lost; check readback before retrying.

Controls are unavailable until their catalog and fresh readback arrive, and
while the inverter or WS is disconnected. Sensor data and settings delivery
remain independent of MQTT fast-data mode; local demand creates no additional
MQTT control entities or telemetry. A broker outage cannot trigger MQTT's reboot
timeout in `home_senble`. Existing cloud delivery and commands remain supported.

## Verification

Run from the `solarbox_ha` root. Tests use simulated endpoints and temporary HA
configuration; they do not restart an existing instance or operate hardware.
Test with explicit image tags `2025.11.3` and `2026.10.1`; a locally cached
`stable` image can point to an older Home Assistant version. Substitute either
explicit tag for `stable` in the commands below.

```bash
docker run --rm --entrypoint python -v "$PWD:/work:ro" \
  ghcr.io/home-assistant/home-assistant:stable /work/ha_test/test_local_ws.py
docker run --rm --entrypoint python -v "$PWD:/work:ro" \
  ghcr.io/home-assistant/home-assistant:stable /work/ha_test/test_local_ws_runtime.py
docker run --rm --entrypoint python -v "$PWD:/work:ro" \
  ghcr.io/home-assistant/home-assistant:stable /work/ha_test/test_inverter_settings.py
docker run --rm --entrypoint python -v "$PWD:/work:ro" \
  ghcr.io/home-assistant/home-assistant:stable /work/ha_test/test_inverter_settings_runtime.py
docker run --rm --entrypoint python -v "$PWD:/work:ro" \
  ghcr.io/home-assistant/home-assistant:stable /work/ha_test/test_entity_naming_runtime.py
```

The settings fixture mirrors the firmware-generated catalog; the firmware host
test checks it against actual code generation when both repositories are present.
Tests cover all three control platforms, actual HA service calls, readback-only
state, errors/timeouts, concurrent request correlation, fresh-state requirements,
reloads and reconnects without replay. Naming tests cover configured/default
prefixes, registry migration, custom IDs/names, collisions and prefix changes.
Legacy tests cover scaling and dynamic
BMS cells. Real TCP/BLE readback, ESP32 heartbeat/Wi-Fi recovery, simultaneous
clients and broker-outage operation require hardware checks. Flashing and
production deployment are separate steps.

## MQ sensor profile and verification

Choose **MQ + BMS** in setup or Configure for `home_mqble.yaml` local firmware.
Its MQ names and units follow `home_mq2ha.yaml`; local native fields are
in native units and must not receive the raw BMS scaling a second time. MQ
charging current/power are exposed as positive values. MQTT payloads retain the
existing negative-charging convention and daily PV Wh units.

For both **MQ + BMS** and **MQ only**, all numeric sensors remain available
and report `0` while the dongle is offline, including during initial connection
and WebSocket disconnections. This includes energy counters, Wi-Fi signal,
uptime, and existing BMS cell sensors. Cached readings are preserved and resume
when the dongle is online; fields without readings then remain unknown. Text
and binary sensors retain their existing availability behavior.

Run the profile tests in an isolated HA container, without mounting a live HA
configuration or restarting an installed instance (run from `solarbox_ha`):

```bash
docker run --rm --network none \
  -v "$PWD:/work:ro" -v "$PWD/../solardongle:/firmware:ro" -w /work \
  --entrypoint python ghcr.io/home-assistant/home-assistant:stable \
  tests/test_sensor_profiles.py
```

These tests exercise profile defaults, all three entity sets, names against the
reference YAML, dynamic cells, units/signs/text, profile persistence, registry
preservation and control exclusion. Actual radio/WS behavior requires hardware.

The MQ profile prefers native BMS capacity readings. When a native capacity key
has never arrived, total battery capacity falls back to cloud `cap / 1000` Ah,
and capacity remaining uses `cap / 1000 * SOC / 100`, matching the webapp (SOC
clamped to 0–100%). SOH does not modify these two readings. Missing or invalid
inputs stay unknown; an explicit native unknown remains unknown. Native
temperatures retain their own ordering, which differs from cloud indices.
Local MQ powers retain fractional watts; cloud integer power is the fallback.

## MQ without BMS

Version `1.2.1` adds **MQ only (home_mq.yaml)** to setup and Configure.
For `solardongle/home_mq.yaml` firmware, select this profile and enter
`http://<dongle-ip>:8001` with the dongle's `dg-xxxxxx` Device ID.
It exposes MQ controller readings, dongle temperature/uptime, Wi-Fi signal,
device information and online status without BMS entities or inverter controls.
MQ battery voltage/current/power remain available from the controller without a BMS.
Local power readings retain fractional watts; cloud telemetry uses the existing
MQ fallback, while native dongle temperature/uptime require the local endpoint.

Existing profiles and their defaults are preserved. Switching to MQ only disables
existing BMS entities and retains their history. Switching back restores entities
disabled by the integration and preserves user-disabled choices. Shared MQ and
dongle entities keep their identities across MQ profile changes.


## JK battery with two temperature probes

Version `1.2.3` adds a manual temperature layout for each BMS slot. In
**Settings → Devices & services → solarbox.uk devices → Configure**, keep
**Inverter + BMS (home_senble.yaml)** selected and set the matching battery's
**temperature layout** to **JK — two probes + MOSFET**. Save to reload.

This shows probes 1 and 2 and a separate power-tube/MOSFET temperature. Extra
probe entities 3–5 are disabled by the integration; their registry records,
history, custom names and IDs are retained. Returning to **Existing layout**
restores entities disabled by the integration while preserving user-disabled
choices. Other battery slots keep their own layout. Existing installations
retain their previous layout until explicitly configured.

The JK layout reads probe 1 from `t1`, probe 2 from `t2`, and MOSFET from `t0`,
converting tenths of a degree to °C once. It applies only to the inverter + BMS
profile; MQ continues using native sensor readings. No firmware update is needed.
Sensor presence is not detected automatically: select this layout only for a
matching JK battery and compare readings with its app. Missing readings remain
unknown.

## Lux inverter with three BMS slots

Version `1.3.0` adds **Lux inverter + BMS (release_luxbleweb.yaml)** to setup and
Configure. Install the updated `release_luxbleweb.yaml` firmware, choose this
profile, enter `http://<dongle-ip>:8001` and use the existing `dg-xxxxxx` Device ID.
The existing default profile is unchanged; selection is manual.

Readings and names follow `firmware/tmp/release_lux3bleha.yaml` and its Lux
includes: individual PV channel voltage/current/power/energy, grid, battery,
load, temperatures, three-phase readings, serial number, uptime and three BMS
slots. HA preserves the reference units and signs, including battery power
positive while charging and negative while discharging. PV energy is displayed
in kWh. BMS inputs are scaled once; capacity remaining is the measured Ah value. Minimum/maximum voltage-cell readings identify a cell number; they are
not voltages. Missing readings remain unknown and measured zero remains zero.

Version `1.4.0` decodes raw WebSocket telemetry in HA. Updated Lux firmware
removes telemetry-only ESPHome sensor objects and `homeSensorData` bindings.
Its existing `ivtdata`/`bmsData` frames carry compact versioned `source` inputs
for precise values absent from the rounded web JSON. HA performs presentation
calculations, including PV current, energy, signed battery flow and phase loads.
`home_senble.yaml` already sends raw JSON and needs no native telemetry objects.

Existing entity keys, names and registry records are retained. Older firmware
sending `homeSensorData` remains supported: an explicitly supplied native value,
including null, wins for that field during the current WS connection. Source
precedence resets on reconnect. Precise local register inputs win over rounded
web packets; missing/invalid inputs remain unknown and removed cells are cleared.
Older raw Lux streams retain the 1.3.1 BMS compatibility fallback, including
estimated remaining capacity from design capacity and SOC. Precise source
readings, including explicit null, take precedence. Other readings needing
absent source inputs remain unknown.

The local catalog supplies 11 inverter numbers, AC-charge 60-minute and standby
switches, and an inverter restart button. HA waits for firmware acceptance, while
setting values update only from readback. Acceptance does not confirm a physical
change. The AC-charge timer reflects dongle automation state. BMS charging,
discharging and balancer switches remain read-only. Dongle administration and
BMS writes are excluded.

Changing profiles disables incompatible entities while retaining registry records,
history, custom IDs/names and user-disabled choices. Lux inverter sensors use
separate stable keys so existing Senergy histories are not reused. Shared BMS
identities remain stable. Local WS has the same trusted-LAN, two-client limit;
there is no automatic cloud fallback or write replay after reconnect.

From `solarbox_ha`, run the Lux tests in an isolated HA container:

```bash
docker run --rm --entrypoint python \
  -v "$PWD:/work:ro" -v "$PWD/../firmware:/firmware:ro" -w /work \
  ghcr.io/home-assistant/home-assistant:2025.11.3 tests/test_lux_profile.py
```

Tests cover reference names, native conversions, unknown/zero handling, foreign
frames, profile registry preservation, read-only BMS switches and actual HA
number/switch/button services against a simulated endpoint. They include reload
without replay and do not operate hardware or restart an installed HA instance.

Raw-only regression tests (repeat with `2026.10.1`):

```bash
docker run --rm --entrypoint python -v "$PWD:/work:ro" \
  ghcr.io/home-assistant/home-assistant:2025.11.3 /work/tests/test_raw_telemetry.py
```

These cover both raw profiles, three battery slots, native compatibility, precise
Lux formulas, missing/zero inputs, shrinking cell lists and source reset. Firmware
must be upgraded after HA for raw-only Lux readings to be available immediately.

The sanitized Lux firmware comparison removes 178 telemetry-only entities:
static RAM drops from 98,832 to 92,152 bytes and the OTA image from 1,603,392 to
1,582,592 bytes. This measures build size; physical free heap and radio behavior
still require hardware acceptance. Both supported HA versions pass the targeted
raw/legacy/settings tests.

### Lux BMS compatibility (1.3.1)

Lux BMS entities prefer native readings in `homeSensorData`, followed by precise
raw source inputs. Older web firmware's raw `bmsData` supplies voltage, signed current and
power, SOC, cycles, temperatures, cell voltages and charging/discharging flags.
Raw values use the same scaling and temperature ordering as the generic BMS
profile. Raw `cap` is design capacity in mAh; remaining capacity is estimated as
`cap / 1000 × SOC / 100` Ah with SOC clamped to 0–100%. A supplied native value,
including zero or an explicit null, remains authoritative. Entity IDs and names
are preserved. Restart Home Assistant after replacing the integration files.

### Unknown cell readings with raw-only Lux firmware

The raw-only `release_luxbleweb.yaml` requires JK decoder raw capture even when
native HA sensor bindings are absent. Before the 2026-12-05 firmware correction,
JK precise cell sources were null while the legacy cell array was populated.
The Lux profile intentionally respects these explicit unknowns instead of hiding
them with rounded fallback data. Install the corrected firmware with Solarbox HA
1.4.0 or later; no entity rename, re-pairing or HA decoder change is required.

`tests/test_raw_telemetry.py` also feeds synthetic frames emitted by the production
firmware JK02 decoder and raw helpers through the coordinator and actual cell
entities for all three slots. It covers 24S/32S decoding, 16→4→16-cell changes,
precise voltages and explicit unknown/recovery. To refresh that fixture, run from
`firmware/`:

```bash
python3 tests/test_jk_raw_sources_host.py --fixture-output ../solarbox_ha/tests/fixtures/jk_raw_bms.json
```

The fixture contains synthetic values only. Existing native/reconnect precedence
and cell identities remain unchanged. These tests do not establish live BLE or
installed HA acceptance and do not flash a device.
