# Mobile App / WLAN Control — Pi side

Claude/Codex-facing knowledge for the phone-control subsystem. The full
user-facing spec (install, deploy, complete wire protocol, error codes,
commissioning, teardown) is in `raspi/mobile/README.md`; the app-side
structure is in `mobile_app/README.md`; the delivery-test record is in
`raspi/mobile/TEST_REPORT.md`. This file keeps only what a future
Claude/Codex session needs to orient quickly, plus the decisions and
open points — it does not restate the protocol tables.

See the root `CLAUDE.md`'s "Mobile App / WLAN Control" section for how
this fits the whole system, and its Safety section for the two
directly-related firmware/watchdog hardening changes.

## Status

- **Built, simulation- and unit-tested; real on-vehicle driving with a
  phone/gamepad is NOT yet validated.** Delivered services run in
  simulation. Python + Flutter test suites pass, and a real WLAN/BLE
  radio path plus a private fake-watchdog socket were exercised, but the
  motor instance/direction mapping, a real phone joining the WLAN, the
  actual gamepad model, and response times under real load are all still
  unverified (`TEST_REPORT.md`).
- Lives on branch `mobile-app-architecture` / **PR #35** (author
  `zaroc-dev`), targeting `develop`, **not yet merged**.
- App versions so far: BLE up to 0.2.0 → TCP/WLAN from 0.3.0 → launcher/
  discovery + logs + SSH shell in 0.4.0 → **protocol v2, access code
  removed in 0.5.0**.

## Architecture at a glance

```
Touch / Android gamepad -> Flutter + input adapter
  -> WLAN/TCP 10.42.0.1:8765 (WLAN-only admission, acked sequence numbers)
  -> wifi_server.py -> control_core.py
  -> bridge.py (only with --live) -> existing watchdog -> LIN -> STM32
```

- `control_core.py` — hardware-independent state machine: single-owner
  control claim (one phone at a time), replay protection via sequence
  numbers, left/right mixing (differential drive), heartbeat, limits,
  shared stop ramp. **This is the first place two-motor differential
  drive is actually coded**, even though only one motor exists in
  hardware today.
- `bridge.py` — a persistent IPC client of the existing
  `raspi/watchdog/watchdog.py`, **not a new LIN master**. Before each
  speed round it checks both motor statuses and `current 0`; a
  non-finite current or >15A blocks driving, matching the watchdog's own
  limit. On any fault it closes the client, which triggers the
  watchdog's stop of *every* known motor.
- `wifi_server.py` — stdlib-only TCP server (Python 3.7), one control
  thread; one TCP connection = one peer identity. Replaces the old
  `ble_server.py` transport; the state machine/limits above are
  transport-independent and unchanged from the BLE era.
- `network_policy.py` — `allowed_networks` peer-address gate (default
  `10.42.0.0/24` + loopback); the admission mechanism since 0.5.0.
- `log_server.py` (`:8081`) — separate read-only process (fixed log
  list + journals) so file reads / `journalctl` never touch the control
  loop; safe to (re)start next to a live session (`deploy.sh
  --logs-only`).
- `install.py` / `deploy.ps1` / `deploy.sh` — install/deploy without
  ever starting the motor; `-BuildApk`/`--build-apk` builds, tests and
  publishes the APK to the `:8080` download page.
- `live_session.py` / `commission.py` — both **dry-run by default**;
  live needs explicit `--live` + consent (see below).

## Decisions / things not to "fix" blindly

- **WLAN-only admission (protocol v2), by design.** No per-message auth,
  no access code, no HMAC since 0.5.0 — WPA2 of the MotorPi WLAN carries
  integrity/confidentiality, and `network_policy.py` keeps Ethernet/the
  home LAN out. Consequence to keep in mind: any device on the MotorPi
  WLAN can take control while no other phone holds it. Discovery over
  the home LAN (`motorpi.local`) shows the Pi unreachable *on purpose*;
  widen `allowed_networks` only for LAN development.
- **The Pi config carries live/mapping state, not the repo.** `left`,
  `right`, `left_dir` (`cw` = positive sign, `ccw` = inverted),
  `right_dir`, `mapping_verified`, `live` live in
  `/etc/motorpi-mobile/config.json` on the Pi. WLAN password in
  `/home/pi/auto/mobile/access.txt` (0600). **Never copy passwords/keys
  into the repo or the download folder.**
- **Behavior deliberately shared with `joystick.py`:** setpoints under
  500 rpm collapse to zero (anlauf band); stop is a proportional ramp
  over ~1s, never a jump to 0 after real motion; no stop merely from an
  unchanged input or a normal touch release. Heartbeat loss is caught at
  0.6s; the server also drops the TCP socket after 3s without a valid
  packet and frees the session.
- **Error locking:** error 3 (hardware/IPC/overcurrent) stays locked and
  cannot be reset from the app. Errors 4 (motors/current sensor
  unreachable) and 5 (firmware stall `sys_error=-65`) self-recover —
  setpoints zeroed, "ready" dropped, and on a stall the Pi sends
  `reset <motor>`; driving resumes only after a fresh **Start** in the
  app.

## Open points / caveats

- **Open P2, decide before vehicle driving: one-sided deadzone while
  steering** (Codex review of PR #35, Dec 2026). The coast ramp
  (`control_core.py`) only applies when `mix()` is zero for *both*
  motors. When steering puts just one wheel inside the 500 rpm deadzone,
  that wheel jumps straight to 0 (e.g. 720 → 0 rpm) while the other
  keeps running (780 rpm) — the existing mixing logic, but a possible
  steering jerk. Whether, and how fast, that wheel should ramp down is
  deliberately left open; `test_one_motor_in_deadzone_follows_target_
  without_coast` pins today's behaviour until then. Tracked as **Issue
  #36**, together with the same held-neutral hard stop still present in
  `raspi/control/joystick.py` (fixed here in `control_core.py`, not yet
  there) — the two driving paths implement mixing/deadzone/ramps
  independently.
- **In-app SSH shell is intentionally unrestricted during testing.** It
  bypasses the app's safety logic and the Motor Execution Consent rule —
  it can start motors directly as any Pi user. Host key is pinned on
  first use (SHA-256 shown; "Schlüssel vergessen" to re-pin after
  re-imaging). Revisit before any non-testing use.
- **The subsystem's safety-relevant firmware/watchdog changes are not
  yet mirrored into `STM32/CLAUDE.md` / `raspi/watchdog/CLAUDE.md`** —
  only into the root `CLAUDE.md` Safety section so far. See the STM32
  LIN-comm failsafe (`LIN_COMM_TIMEOUT_MS`, `sys_error=-9`) and the
  watchdog single-lock multi-motor stop + crash-resistant disconnect.
- **Protocol/version skew refuses cleanly:** apps up to 0.4.0 and a v1
  Pi reject a v2 peer ("Unbekanntes Pi-Protokoll") and vice versa —
  update app and Pi service together (`deploy.ps1 -Install -BuildApk`).
- **Not an emergency stop.** The app does not replace a physical E-stop;
  response times under real vehicle load are unmeasured.
- Branch `mobile-app-architecture` still carries the pre-2026-10-24
  `PROCESS.md`/`AGENTS.md` (issues/*.md review channel); `develop`/`main`
  moved the Claude↔Codex channel to GitHub PR/issue comments. Expect to
  resolve that in PR #35's merge, not here.
