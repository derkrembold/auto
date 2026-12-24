# raspi — Context for Claude Code

This folder contains the code that runs on the Raspberry Pi. The Pi itself
is a pure execution node with no git checkout of its own — development and
versioning happen here in the repo, deployment happens via SCP/SSH.

## Access

- **Hostname:** `motorpi.local` (mDNS — usable on the local network,
  independent of a changing IP)
- **User:** `pi`
- **Auth:** SSH key (ed25519), passwordless. Key lives at
  `C:\Users\rembo\.ssh\id_ed25519` — **not** inside this repo.
- There is a second Raspberry Pi on the same network — do not confuse
  them. Only `motorpi.local` is the motor controller Pi.

Connection test:
```
ssh pi@motorpi.local
```
Should log in directly without a password prompt.

## Deployment Pattern

Code from `raspi/control/` resp. `raspi/watchdog/` is pushed to the Pi via
`scp`/`rsync`, executed there, and results/logs are read back. No manual
editing of code directly on the Pi — always make changes here in the repo,
then redeploy, so the repo and the actual state on the Pi don't drift
apart.

**Use `raspi/deploy.sh`** (or the `/deploy-raspi` skill, which just runs
it) rather than hand-picking `scp` commands — it's the one place that
knows the correct file list and the `CLAUDE.md` naming-collision gotcha
below. Copy-only, never executes anything on the Pi.

**Deploy target:** `/home/pi/auto/` — deliberately separate from the old
`/home/pi/LIN/` directory, which holds the pre-existing LIN bus code this
project's `raspi/control/` was originally copied from (kept there untouched
as reference, full of old test scripts and editor backups). `/home/pi/auto/`
is the clean deploy target for this repo's `raspi/` code going forward.

**Flat directory, watch for name collisions:** all `raspi/*` source files
deploy into that one flat directory (needed for `linaddresses.py` to be
importable by both `control/` and `watchdog/` code without cross-folder
import machinery). This already collided once: `raspi/CLAUDE.md` and
`raspi/watchdog/CLAUDE.md` are both named `CLAUDE.md` — deploy the
watchdog one as `watchdog-CLAUDE.md` to avoid silently overwriting the
other. Same caution applies to any future same-named files across
`raspi/` subfolders.


## Structure

- `control/motorcontrol.py` — small interactive CLI (`speed <value>`
  command, 0 = stop, plus `pi <p_delta> <i_delta>`/`hal`/`rpm`/`temp`/
  `current`/`errors`, `help`, `exit` to quit).
  **Multi-instance addressing (2026-09-11):** every motor/current-sensor
  command now takes a required instance number as its FIRST argument
  (`speed <motor_instance> <value>`, `current <sensor_instance>`, ...) —
  no default, an out-of-range or missing instance is rejected before
  touching the bus. `selftest` is the one exception, not yet
  instance-parameterized. Full design/reasoning in
  `watchdog/CLAUDE.md`'s "Multi-Instance Addressing" section — not
  duplicated here. `pi` (replaced the
  on/off status-LED toggle 2026-08-18, same `cntl0mot` PID and
  checksum-gate, see `STM32/CLAUDE.md`'s Motor Control section and
  `watchdog/CLAUDE.md`'s `linbus.set_pi()`) sets `KP`/`KI` for
  `picontrol()`'s PI controller as `firmware_default + delta` — always
  relative to the hardcoded default, never cumulative against whatever
  is currently applied, so repeated calls (or a grid/gradient search
  loop) never drift and don't need to track prior state. Each delta is
  a signed byte ×100 on the wire (`PI_DELTA_MIN`/`MAX` in
  `watchdog.py`, -1.28..1.27) — not calling `pi` at all leaves both
  gains at their firmware defaults (`KPDEFAULT`/`KIDEFAULT` in
  `main.c`). **Confirmed on real hardware (2026-08-19)** — see
  `STM32/CLAUDE.md`'s Commutation & Control section for the specific
  boundary-value test evidence from that day's log check. `errors`
  (added 2026-08-12) reads
  the currentsensor's `st1cur` — its last 8 error codes (most recent
  first, `currentsensor/firmware/main.cpp`'s `errorstorage` ring
  buffer), decoded via `linbus.get_error_history()`/
  `CURRENTSENSOR_ERROR_NAMES` into both raw codes and names (`SYN`/
  `PAR`/`PID`/`MSI`/`CHK`/`TIM`/`IND`/`NUM`, mirroring
  `currentsensor/firmware/errors.hpp`). Currentsensor-only — the motor
  side has no equivalent error-*history* ring buffer (its `st3mot` is a
  single running counter for a different, specific purpose, see
  `selftest` below). Deliberately
  **not** auto-triggered by a failed `current` read — kept as its own
  explicit, manually-invoked command (discussed 2026-08-12): automatic
  follow-up queries would make `current`'s behavior context-dependent
  and harder to predict/test, and conflicts with this project's general
  preference for explicit over implicit bus activity (e.g.
  `poll_current()`'s observe-only stall signature, below).

  `selftest` (added 2026-08-13, extended 2026-08-13/14/15) does the
  following in one call, ~2s total:
  1. Exercises the currentsensor's `cntl0cur` test hook end to end via
     `linbus.currentsensor_selftest()`: injects a known non-zero pattern
     into `errorstorage` (`0x01`/`0xab`), reads it back via `st1cur`,
     resets it to zero (`0xcd`/`0x0c`), reads it back again. Piggybacks
     on `cntl0cur`'s pre-existing LED-test bytes rather than a dedicated
     pid — deliberate, discussed 2026-08-13: the only caller is this
     project's own `motorcontrol.py`, so the coupling (LED test and
     errorstorage inject/reset always happening together) has no real
     cost.
  2. (Added 2026-08-15) Deliberately provokes currentsensor's
     `cntl0cur` checksum gate (`main.cpp` — see `currentsensor/CLAUDE.md`'s
     Status section for the bug this fixed): sends the *inject* bytes
     (`[0x01,0xab]`) with a deliberately wrong checksum via
     `linbus.provoke_currentsensor_checksum_error()` /
     `Lin.write_bad_checksum()`. Reads `st1cur` before/after — expects
     `errorstorage[0]==-5` (CHK, logged unconditionally either way) but
     critically `errorstorage[1]==0`, not `0x11` (proves the inject
     action was actually *skipped*, not just that a mismatch was noted —
     stronger than detection-only). Also reads `st3mot`
     (`linbus.get_motor_counters()`) before/after to confirm the STM32's
     own counters stay completely unchanged — this message is addressed
     to the currentsensor, not the motor, so the STM32's `is_our_write`
     scoping should exclude it even though it still tracks the frame on
     the shared bus. Uses the inject bytes specifically, not the reset
     bytes — reset's effect (zero everything) would be indistinguishable
     from "already zero" and wouldn't actually prove anything.
     **Confirmed against real hardware (2026-08-15):** run twice
     (`runs/2026-08-15_cs_checksum_test/`), both times `errorstorage[1]`
     stayed `0` and both STM32 counters stayed flat, while the other two
     parts below moved only their own respective counter — all three
     provocations confirmed mutually isolated.
  3. Deliberately reproduces, on demand, the 2026-08-11 STM32 bus-hang
     scenario and confirms both sides actually caught it
     (`linbus.provoke_bus_hang_timeout()`, see `STM32/CLAUDE.md`'s and
     `currentsensor/CLAUDE.md`'s Status sections for the full story):
     arms a `cntl0cur [0xfa,0x17]` sabotage flag on the currentsensor
     that forces its next `st0cur`/`st1cur` reply to abort after 1 byte,
     triggers a real `st0cur` read to fire it (this read times out,
     `ret=-5`, expected), then reads `st3mot` (`linbus.get_motor_counters()`
     — the STM32's `HAL_GetTick()` bus-hang-timeout counter,
     `bodyTimeoutCount`) and `st1cur` before/after to confirm both
     incremented/logged the event.
     Confirmed against real hardware repeatedly, motor both idle and
     running — see the CLAUDE.md sections above.
  4. (Added 2026-08-14) Deliberately provokes the STM32's `checksum_ok`
     gate (`main.c`'s main-loop dispatch on `cntl0mot`/`cntl1mot`/
     `cntl2mot`/`cntl3mot` — see `STM32/CLAUDE.md`): sends a `cntl3mot`
     (speed) write with a deliberately wrong checksum via
     `linbus.provoke_checksum_error()`, value fixed at 0 so it's safe to
     call without Motor Execution Consent even if the gate were broken.
     Reads `st3mot`'s `checksumErrorCount` before/after to confirm it
     went up by exactly 1. Detection-only — doesn't itself prove the
     motor's setpoint stayed unchanged; a direct `rpm`-based before/after
     check with a real nonzero speed would need its own, separately
     consent-gated command, not yet built. **Confirmed against real
     hardware (2026-08-14):** run twice, motor idle and running at 500 —
     `checksumErrorCount` went up by exactly 1 both times, independent
     of the `bushang_test` part's own `bodyTimeoutCount` counter (which
     kept climbing on its own, `checksum` stayed flat during that part).
     See `STM32/CLAUDE.md`'s Status section for the full readout,
     including an incidental `rpm`-trace confirmation that the rejected
     write had no effect on the actual setpoint.

  `current` reads the current sensor board's two
  ACS712xLCTR-20A chips (one per motor — see `currentsensor/CLAUDE.md`'s
  Hardware section) via `linbus.get_current()`: `val1`/`val2` are amps,
  converted from the raw 10-bit ADC reading on this (Raspi) side, not on
  the AVR — see `linbus.py`'s `_adc_to_amps()`/`ACS712_*` constants
  (Vcc=5V, 2.5V=0A confirmed against hardware, 100mV/A per the
  ACS712xLCTR-**20A** datasheet). Its
  firmware doesn't read its own instance-strap pins yet either (unlike
  the motor's `hwbits`, see `watchdog/CLAUDE.md`'s `linbus.py` constants)
  so it's addressed at instance 0 for now — fine while only one physical
  sensor exists. This is a manual/CLI read only, not wired into the
  watchdog's stall-check safety logic (see `watchdog/CLAUDE.md`'s
  Two-Layer Safety Check section — that integration is still open,
  deliberately deferred until the sensor's readings are trusted).
  Arrow-key command history via `readline` (Unix/Pi only,
  import is guarded so it doesn't break local Windows testing). Holds
  one persistent IPC connection to the watchdog for the whole session —
  does **not** open `/dev/ttyS0` itself, no `RPi.GPIO`/`serial`
  dependency at all. See `watchdog/CLAUDE.md`'s Connection Model section
  for why it's persistent (instant disconnect detection) rather than
  reconnecting per command. Logs every command/reply to `motorcontrol.log`
  (also echoed live to the terminal) via the shared `control/logsetup.py`
  — see `watchdog/CLAUDE.md`'s log-format section for the full design
  (rotation, why the file always has full detail).
- `control/logsetup.py` — shared logging setup (`logsetup.configure()`)
  used by all four `raspi/` scripts below and by `watchdog/watchdog.py`.
  Rotating log file per script (one generation kept as `<name>.log.1`),
  always full detail in the file, independently-leveled optional
  terminal echo. See `watchdog/CLAUDE.md`'s log-format section — that's
  where the design reasoning lives, not duplicated here.
- `control/validate_speed.py` — standalone script implementing the
  speed-ramp validation sequence from root `CLAUDE.md`'s Open Points
  (0 → 400 → 800 → 1200 → 800 → 400 → 0 → -400 → -800 → -1200 → -800 →
  -400 → 0, checking `rpm` and `current` after every step — `current`
  read once per step, not on a separate schedule, since `SETTLE_TIME`
  (3s default) already exceeds the current sensor's ~1s on-board
  averaging window). Prints CSV
  (`elapsed_ms,speed,rpm,current_val1,current_val2`) to stdout — same
  shape `/plot-step-response` already knows how to plot, plus a `speed`
  column since this is a multi-step ramp, not one fixed target. Not a
  pytest test case (real hardware, see Test Suite Policy below) — run it
  directly (`python3 validate_speed.py`) with the watchdog already
  running `--live`. Falls under Motor Execution Consent below like any other
  motor command, whether run manually on the Pi or triggered remotely.
  Uses one persistent connection for the whole sequence (imports
  `SOCKET_ADDRESS` from `motorcontrol.py`), deliberately not the
  one-shot `send_command()` helper — a one-shot connection's immediate
  disconnect would trigger the watchdog's stop-on-disconnect after every
  single step. Every command/reply also logged to `validate_speed.log`
  (file only, not echoed to the terminal — stdout is reserved for the
  CSV stream above).
- `control/validate_motor_currentsensor.py` — standalone script
  regression-testing motor+currentsensor bus coexistence: steps speed
  through `[0, 500, 1000, 500, 0]`, and after each step (following a
  `SETTLE_TIME` pause) sends `current`, `hal`, `rpm` in turn. Built
  2026-08-07 specifically to catch the LIN receive-state-machine hang
  found that day — STM32's `HAL_UART_RxCpltCallback` didn't re-arm UART
  reception for a recognized-but-foreign pid (`st0cur`, when `current`
  is queried while the motor is running) — see `STM32/CLAUDE.md`/
  `currentsensor/CLAUDE.md` for the fix on both sides. Same one-
  persistent-connection and Motor Execution Consent reasoning as
  `validate_speed.py` above.
- `control/capture_step_response.py` — standalone script: `speed 0` →
  `speed 1000` (`TARGET_SPEED`, overridable via `--target-speed`, +/-,
  added 2026-08-27 — see root `CLAUDE.md`'s Grid Search section for why
  `run_grid.py`'s own separate, duplicated `TARGET_SPEED` constant
  would also need updating, silently, or its ISE scoring breaks) (step
  input), then samples `rpm` every 200ms for 7s
  (`DURATION`, shortened from 8s 2026-08-21 — see root `CLAUDE.md`'s
  Grid Search section for the reasoning: enough margin over the ~2-3s
  settling time observed at default gains to still show a slower-
  settling/untested P/I candidate's true behavior, without running the
  motor longer than needed) — measured from the step, not from the
  initial `speed 0`, always ending with a **staged soft stop**
  (`_soft_stop()`, added 2026-08-20), not a single abrupt `speed 0`.
  Runs after the sampling loop closes (so it doesn't affect the CSV or
  any score computed from it), reduces `target_speed` to 0 in
  `STOP_RAMP_STEPS` (5) evenly-spaced steps over `STOP_RAMP_DURATION`
  (1.0s) — e.g. 1000→800→600→400→200→0. Found live (2026-08-20): a
  single abrupt `speed 0` after a sustained run stopped the motor
  harder than a plain coast-down would, plausibly the PI controller
  reacting aggressively to a sudden large negative error rather than
  the rotor just freewheeling down. Deliberately a **Python-side**
  ramp, not a firmware one — `updateramp()` stays disabled
  (`updateramp(false)`, see `STM32/CLAUDE.md`'s Commutation & Control
  section) so the *start* of the step stays an unramped true step for
  characterization; this only smooths the stop. Prints CSV
  (`elapsed_ms,rpm,current_val1,current_val2`) to stdout — does not
  write a file itself, the caller (human or Claude capturing the SSH
  output) decides where it's saved, e.g. `runs/` in the main repo (see
  root `CLAUDE.md`'s Repo Structure). `current` is sampled at its own,
  much slower `CURRENT_SAMPLE_INTERVAL` (default 1.0s, not every 200ms
  row) — the current sensor's own on-board averaging window is ~1s (see
  `currentsensor/CLAUDE.md`'s `countmax`/`OCR1A` tuning), so sampling it
  faster would just re-read the same averaged value; `current_val1`/
  `current_val2` are blank on rows where it wasn't sampled that tick.
  Same one-persistent-connection and Motor Execution Consent reasoning
  as `validate_speed.py` above. Sampling is scheduled against the
  absolute start time (not accumulated sleeps) so per-sample LIN
  round-trip latency doesn't drift the interval over the run. Every
  command/reply also logged to `capture_step_response.log` (file only,
  same stdout-stays-clean-for-CSV reasoning as `validate_speed.py`).
  **Gotcha confirmed live (2026-08-22): running this directly/
  interactively without redirecting stdout loses the CSV entirely** —
  the script itself never writes a file (by design, see above), so if
  the caller doesn't save stdout somewhere, the data only ever existed
  in a terminal that then scrolled away. Recoverable after the fact
  only because `capture_step_response.log` independently timestamps
  every `rpm`/`current` command and reply — the same data can be
  reconstructed from those lines (elapsed time relative to the `speed
  <target>` send), just not as conveniently as having the real CSV.
  Redirect stdout to a file (`python3 capture_step_response.py >
  runs/mytest.csv`) for any future ad hoc/direct run that isn't going
  through `run_experiment.py`/`run_grid.py` (which already save it
  properly).
  Both this and `validate_speed.py` above have their pre-flight checks
  (watchdog running? client already connected?), consent gating, and
  output-saving convention written up once in the `/run-raspi-validation`
  skill — use that instead of re-deriving the steps each time. Once a
  capture CSV exists, `/plot-step-response` turns it into a dual-axis
  rpm+current PNG chart.

  **Optional `--p-delta`/`--i-delta` (added 2026-08-19):** if given
  (both or neither), sends `pi <p_delta> <i_delta>` as the very first
  command, before `speed 0` — see the `pi` command entry above.
  Deliberately no client-side range re-check here; a rejected `pi`
  (the watchdog's own `validate()` is the single source of truth for
  the -1.28..1.27 range) aborts via `sys.exit()` before the motor is
  touched at all. This is what `run_experiment.py` (repo root) uses to
  set a grid/gradient-search point before capturing its step response
  — see that script's own docstring.

  **`reset`/`hal` now bracket every run (added 2026-09-09):** `reset`
  fires as the very first command (clean firmware baseline — no
  inherited stale `sysError`/counters from whatever ran before), `hal`
  right after (records the starting rotor position). The soft-stop
  ramp is now **conditional**, not unconditional: only runs if `rpm`
  reached at least half of `target_speed` *and* `status`'s `sys_error`
  isn't `STALL_TIM_ERR` — found live that on a genuinely stuck rotor,
  the ramp's own descending nonzero `speed` commands re-armed
  `controlvariableinput` and re-triggered the firmware's stuck-
  detection from scratch. Full reasoning in the script's own docstring
  and `STM32/CLAUDE.md`'s Status section.

  **Mid-run stall detection + one recovery attempt (also 2026-09-09),
  built after `raspi/watchdog/watchdog.py`'s new `burst` verb was
  confirmed (real hardware) to reliably escape a specific, reproducible
  Mittelrast stall (Hall state 2/`010`, between states 2 and 3 — see
  `STM32/CLAUDE.md`).** 1.0s into the step, if `rpm` is still 0 and
  `status` confirms a latched `STALL_TIM_ERR`, sampling stops and a
  random *recovery sequence* runs (`STRATEGIES` catalog: `speed0`/
  `speed_plus`/`speed_minus` (±500)/`speed_max_plus`/`speed_max_minus`
  (±1000, added 2026-09-10 — from the 010/110 Mittelrast a `speed 1000`
  start usually breaks free where `speed 500` doesn't)/`pulse_plus`/
  `pulse_minus`/`burst_cw`/`burst_ccw`, 2-3 steps, max 1 `burst`/2
  `pulse`/1 full-speed (`speed_max_*` combined) per sequence, never the
  same strategy twice in a row, ≥100ms between every step —
  deliberately conservative given this is what the 2026-09-08 MOSFET
  failure was about; the full-speed cap is because forward-then-reverse
  at full power is the shape closest to that failure). The **entire step is then retried from scratch**;
  the retry's rpm trajectory is the raw evidence of whether the
  sequence worked (no script-computed success/fail label — see the CSV
  below). A second stall on the retry aborts (`sys.exit()`, no second
  sequence); otherwise the retry's rows become the CSV. Confirmed live
  2026-09-09: recovered from a *different*, previously-uncharacterized
  Mittelrast (Hall state 0/`001`) via `burst_ccw` (until then untested)
  — the mechanism generalizes beyond the one specifically-known stuck
  position. Also confirmed live that the known 010/110 Mittelrast is
  **not always** recoverable even by its previously-successful exact
  `burst_cw` recipe — real variability, not a guaranteed fix. Full
  design discussion and every constraint's reasoning are in the
  script's own module docstring, not duplicated here.

  **`recovery_sequences.csv`** (repo-adjacent on the Pi, deliberately
  *not* using `logsetup`'s rotation — meant to keep growing forever as
  training data for the planned learning/decision-tree work, see
  `raspi/watchdog/CLAUDE.md`'s "Planned Learning Algorithm" section).
  **Schema reworked step by step with the user 2026-09-10 — two rows
  per recovery attempt, both plain appends, joined by `timestamp`
  (microsecond precision, a unique key):**
  - phase `"sequence"`: `hal_before_sequence`/`status_before_sequence`
    (state the sequence started from) + `sequence` + `hal_after_
    sequence`/`status_after_sequence` (what it did). Written right
    after the sequence runs — a self-contained "sequence X, from state
    Y to state Z" example on its own. `sequence` logs the *exact
    commands sent* (e.g. `"speed 500;speed 0;burst 500 10 -1000 5"`),
    not the catalog's abstract strategy names (their parameter values
    may change later).
  - phase `"retry"`: `rpm_1s`/`rpm_1p5s` — the retry's rpm at ~1.0s
    and ~1.5s in — plus `status_after_retry` (added 2026-09-10), the
    full `status` reply read once right after the retry's sampling
    ends. Raw values, no success/fail label — the analysis tool picks
    (and can re-pick) the threshold. `status_after_retry` catches a
    real 2026-09-10 case: a retry logged `rpm_1s`/`rpm_1p5s` = 475
    with the motor not actually turning (spurious Hall-chatter edges,
    see `STM32/CLAUDE.md`); a latched `STALL_TIM_ERR` there despite a
    nonzero rpm is the tell. A `"sequence"` row with no matching
    `"retry"` row = the retry broke/was interrupted before
    measurement; that absence is itself a signal.

  **Dual-motor support (2026-09-17, Issue #4): `--motor0`/`--motor1`**
  (renamed same day from `--motor`/`--motor2` after a live mixup where
  an intended dual-motor run silently fell back to single-motor
  because `--motor2` was never given — the asymmetric naming, one flag
  with no number and one jumping straight to "2", contributed directly
  to that. `--motor1` omitted = single-motor mode). Built and
  pytest-tested — **not yet confirmed on real hardware.** Fails fast,
  before touching the motor: `--motor0`/`--motor1` given the same
  value, a duplicated `--motor0`/`--motor1` flag (`_OnceAction`), or a
  rejected `reset` reply (invalid instance) all abort immediately, same
  "check the reply, abort before proceeding" pattern the `pi` rejection
  check already used. Same `target_speed` for both (design decision,
  not independently settable in this first version); launch is two
  sequential `speed 0`/`speed <target>` LIN writes per motor (motor0
  first, motor1 second — a real, documented millisecond-scale stagger,
  not literal simultaneity, LIN has one master). CSV gains a second rpm
  column (`elapsed_ms,rpm_a,rpm_b,current_val1,current_val2`).

  Stall handling — designed step by step with the user around
  **selectivity** between this script's own recovery (the "inner"
  handler) and the watchdog's background stall check (the "outer"
  backstop, see `watchdog/CLAUDE.md`'s Two-Layer Safety Check/§6.3):
  the stalled motor is **reset before** logging or running recovery,
  not after — this confirms the stop and clears
  `speed_became_nonzero_at` on the watchdog side, so its background
  check has nothing left to see for that instance during the recovery
  window (`pulse`/`burst` don't touch that bookkeeping either, so it
  stays cleared throughout). Three cases, all ending with a soft-stop
  ramp (never abrupt) for whichever motor is still healthy:
  - **One motor stalls (first attempt):** reset it first, *then*
    soft-stop-ramp the healthy motor (this order specifically, the
    user's own call — confirm the stalled one is safe before touching
    the other) → recovery sequence on the stalled motor only → retry
    both (hard step, no ramp-up).
  - **A motor stalls during the retry** (either one): reset it, **no
    second recovery sequence** (existing "second stall = give up"
    policy, now motor-agnostic) → soft-stop-ramp whichever is still
    healthy → abort.
  - **Both stall on the first attempt:** reset both, **no recovery
    attempted at all** — the user's own call: "da stimmt was
    grundsätzlich nicht" (something is fundamentally wrong), not a
    per-motor problem. Abort.

  `recovery_sequences.csv` gained a `motor_instance` field (also now
  populated by the single-motor path) and a `"both_stalled"` phase for
  the third case above (a diagnostic `hal`/`status` snapshot per
  motor, no sequence). `p_delta`/`i_delta` (if given) go to both
  motors identically, matching the same-`target_speed` decision.

  **Any pre-existing `recovery_sequences.csv` on the Pi must be cleared
  by hand before a schema-changed script runs** — this happened three
  times now: 2026-09-10 the single-row schema became the two-phase one
  (column set and `sequence`'s meaning both changed), the same day
  `status_after_retry` was appended to the field list, and 2026-09-23
  a `source` field was added (see `joystick.py`'s entry below —
  `RECOVERY_LOG_PATH`/`RECOVERY_LOG_FIELDS`/`_append_recovery_row` are
  now genuinely shared between both scripts, imported by `joystick.py`
  rather than duplicated). `csv.DictWriter` appends rows against the
  new field order regardless of what header the old file already has,
  so mixing generations misaligns columns. Only ever a handful of real
  rows existed at each change, so clearing costs nothing.

  **Caveat found live 2026-09-09:** the *detailed* per-command LIN
  trace for a given recovery attempt lives only in
  `capture_step_response.log`, which rotates (one generation kept) —
  after ~2 more runs that trace is gone even though the CSV rows
  survive forever. See Issue #14.
- `control/joystick.py` — joystick-driven dual-motor control (Issue
  #19, built 2026-09-21), Process 1 from `watchdog/CLAUDE.md`'s
  "Planned Multi-Process Architecture" section. Reads a Logitech
  Wireless Gamepad F710 (proprietary 2.4GHz dongle, not Bluetooth) via
  `pygame`, computes a differential-drive left/right speed pair, sends
  it to the watchdog over the same persistent-IPC-connection model
  `motorcontrol.py` uses. **Mutually exclusive with `motorcontrol.py`
  by design** (decided 2026-09-18) — only one of the two is ever
  running against the watchdog at once, both because the watchdog's
  accept loop only services one client at a time and because two
  simultaneous command sources for the same motors is itself hazardous.
  Full design writeup (axis mapping formula, deadzone, dead-man
  confirmation, ramp-down, direction-sign convention, calibration via
  `--debug`) lives in the script's own module docstring, not duplicated
  here.

  **Defaults to `--simulate`-equivalent behavior — no `--live` flag
  means no IPC connection is ever opened, every `speed <instance>
  <value>` command that would be sent is only logged/printed instead.**
  Mirrors `watchdog.py`'s own dry-run-by-default/`--live` convention —
  same code-level reinforcement of Motor Execution Consent. `--live`
  is required, every time, to actually drive real motors.

  **`--left`/`--right` (motor instance, required) and `--left-dir`/
  `--right-dir` (`cw`/`ccw`, required)** — same reasoning as
  `capture_step_response.py`'s `--motor0`/`--motor1`: which physical
  motor is mounted left/right, and which wire-sign means "forward" for
  each, isn't knowable until after physical installation. Same
  fail-fast validation pattern reused here too (`_OnceAction` for
  duplicated flags, a same-instance check before anything else runs).

  **`MAX_RPM` defaults to 1200, not the 1400 first discussed** —
  changed 2026-09-18 to match the highest speed actually validated on
  real hardware so far (`validate_speed.py`'s ramp topped out at 1200,
  confirmed 2026-08-04).

  **Dead-man confirmation: periodic re-press (10s default), not
  continuous-hold** — a button edge, not a held state, since a frozen/
  stale HID report (an open, untested question for this controller's
  proprietary dongle) can't fake a fresh edge. Held at 0 before the
  first press and any time the window expires. On expiry: a staged
  ramp-down (`_ramp_down_both()`, its own small implementation, same
  "duplicate rather than import across differently-lifecycled scripts"
  reasoning as everywhere else this pattern is used — not
  `capture_step_response.py`'s `_soft_stop()`), each motor ramping
  independently from its own last commanded speed.

  **Poll/send rate: 200ms, lowered from the initial 500ms 2026-09-22**
  (Issue #23) — 500ms was the deliberately conservative starting value
  before real bus headroom was known; Issue #24's LIN bus stress test
  found the bus stays clean (zero scheduling lag, zero firmware
  counter deltas) down to 0.05s, real floor between 0.03s and 0.05s —
  so `POLL_INTERVAL_DEFAULT` was lowered to 0.2s, not all the way to
  the 100ms originally discussed, by deliberate choice for headroom
  against that measured floor. Every tick sends unconditionally (live
  computed speed, or 0 while unconfirmed), doubling as the watchdog's
  `IDLE_TIMEOUT` (20s) heartbeat.

  **Axis calibration (`--axis-forward 4`/`--axis-steer 3`/`--axis-lt
  2`) confirmed live 2026-09-21** — right stick only (left stick
  unused for now), via repeated `--debug` captures then a real
  `--live` test (both motors rotated, direction logic consistent). LT
  turned out to be an analog axis on this controller, not a digital
  button — see the dead-man confirmation entry above. `--debug` still
  prints every raw axis value each tick, for recalibration if the
  controller or its driver/mode ever changes. Final `--axis-steer`
  sign and `--left-dir`/`--right-dir` values remain for on-vehicle
  calibration (see the module docstring).

  **Stall recovery (Issue #21), built 2026-09-23.** Red **B** (button
  index 1, calibrated live) fires a recovery attempt on a fresh press
  (edge-detected, so it can't re-fire every tick while held) — but has
  **no effect unless at least one motor is actually stalled**, checked
  live via `status`'s latched `STALL_TIM_ERR`, same check
  `capture_step_response.py`'s `_confirm_stall` uses. On a real stall:
  `reset` the stalled motor(s) (selectivity, same reasoning as Issue
  #4) → a recovery sequence from `GENTLE_STRATEGIES` — a deliberate
  **subset** of `capture_step_response.py`'s own `STRATEGIES`, excluding
  the full-power ones (`speed_max_*`/`burst_*`) rather than gating them
  behind an extra confirmation prompt, since a human may be standing
  right next to a real vehicle during a live attempt — run
  **sequentially** if both motors are stalled, not simultaneously →
  a joint verification step, `speed 800` on **both** motors together
  for 1.5s with `rpm` sampled at 1.0s/1.5s checkpoints (mirrors
  `capture_step_response.py`'s two-checkpoint Hall-chatter-false-
  positive catch) — both motors driven together deliberately, even if
  only one stalled, since #19's stop-all policy already left both at 0
  and testing only one side would lurch a real vehicle asymmetrically
  → logged to `recovery_sequences.csv` → control returns to the
  joystick. The whole flow **blocks the main loop** (stick input fully
  ignored for its ~2-3s duration, same pattern the ramp-down already
  uses) with **no extra consent prompt** — runs entirely within the
  already-`--live`-consented session.

  `recovery_sequences.csv`'s schema is **imported from
  `capture_step_response.py`, not duplicated** — the one deliberate
  exception to this file's "duplicate small behavior across
  differently-lifecycled scripts" pattern, since the CSV itself is a
  genuinely shared, single growing dataset and two independently-
  drifting field-list copies would misalign its columns. Gained a
  `source` field (`"joystick"` vs blank/bench) the same day — see the
  `recovery_sequences.csv` schema note above (Any pre-existing file
  needs clearing by hand). **Not yet live-tested against a real
  stall** — built and pytest-tested this session
  (`raspi/tests/test_joystick.py`); real validation is the next step.

  **Controller vibration feedback (Issue #22), built 2026-10-02.**
  Feasibility confirmed first via a throwaway script: `python-evdev`
  talks directly to the kernel's force-feedback interface, bypassing
  `pygame` entirely (the Pi's installed 1.9.4.post1 predates
  `Joystick.rumble()`; `evdev` installed via `pip3`, not `apt` —
  Raspbian Buster's own package repo is fully EOL/404 as of
  2026-09-28). `evdev` is import-guarded the same way `pygame` is, so
  the module stays importable/testable locally regardless.

  A continuous background check (`--stall-poll-interval`, **0.2s**
  default — its own cadence, separate from the 200ms drive-send tick)
  polls `rpm`+`status` for **both motors every tick** — a real,
  not halved, 200ms-per-motor sampling rate (see the Codex review
  write-up below for why this went back and forth) — and fires one of
  two FF_RUMBLE effects, uploaded once at startup via
  `_open_rumble_device()` (resolves the controller's evdev event-device
  node by pygame-reported name + `EV_FF` capability match, confirmed
  live against real hardware 2026-10-02): a short 1s warning once a
  motor's kickstart attempts start piling up, a long 2s alert on a
  confirmed, latched stall. **Deliberately tracks the *delta* of
  `status`'s `kickstart_count` between polls, not its raw value** —
  `kickStartCount` in `main.c` wraps mod 256 and is never reset except
  by an explicit `reset`, so a fixed-threshold check on the raw value
  would stay permanently tripped after a session's first stall; the
  firmware-internal counter the kickstart threshold actually operates
  on (`stuckwindowcount`) resets every healthy tick but isn't exposed
  over LIN at all. See `_update_kickstart_tracker()`'s docstring and
  the module docstring's "Stall feedback signal" section for the full
  accumulator/reset/wraparound design. The long rumble takes priority
  over a still-playing short one without any explicit interrupt — it
  simply gets its turn once the short one's hardware-bounded duration
  ends on its own, re-evaluated fresh at that point (no pending-state
  tracking needed, agreed as the simpler of two discussed designs).

  **Reviewed by Codex across three passes before first deploy (I-0022,
  2026-10-02) — all findings addressed or explicitly resolved with the
  Autor, see `issues/I-0022.md` for the full exchange:**
  1. **(P1, first pass) The poll's `rpm`+`status` reads are blocking
     IPC calls** — a non-responding motor could cost up to the LIN
     read timeout per read, so polling both motors in one tick could
     delay the next dead-man re-evaluation by several seconds. First
     fix: `_poll_stall_feedback()` checked only ONE motor per call,
     alternating across ticks, and the poll only ran while a nonzero
     speed was actually commanded. **Codex's follow-up pass found this
     silently halved the effective per-motor sampling rate back to
     400ms regardless of `--stall-poll-interval`'s own value** (defeats
     finding #6 below), and separately broke the original cross-motor
     long-over-short priority within one poll (a new short warning on
     motor B could delay an already-known confirmed stall on motor A).
     **Final resolution, after discussion with the Autor:** reverted to
     checking both motors every tick. The blocking risk this was meant
     to bound is tied to a genuine bus/communication failure
     (disconnected/unpowered/crashed controller, or a bus-level fault)
     — **not** to an everyday stall: a stalled motor's firmware stays
     fully LIN-responsive, `status`/`rpm` reads return immediately
     regardless of rotor state, since `sysError = STALL_TIM_ERR` only
     stops the control loop, not the UART/LIN dispatch. A genuine bus
     failure is rare in practice (this project's own two prior bus-hang
     bugs, 2026-08-11 and 2026-09-08, are both long fixed) and bounded
     (~8s worst case, both motors unresponsive at once — not
     unbounded) — judged an acceptable trade-off for real
     200ms-per-motor resolution and for keeping the simpler,
     non-alternating cross-motor priority logic. The poll still only
     runs while a nonzero speed is actually commanded.
  2. `rumble_busy_until` was stamped with a timestamp taken *before*
     the (possibly slow) poll, not after — could let a second effect
     start while the first was still genuinely playing. Fixed: a fresh
     `time.monotonic()` is taken right after the poll completes.
  3. `rpm != 0` was also `True` for `rpm=None` (a failed/unparseable
     read) — `None != 0` in Python — silently wiping a real in-progress
     episode on a transient read failure. Fixed: `rpm is not None and
     rpm != 0`; `rpm=None` now falls through to the same
     stuck-accumulation path as `rpm=0` instead.
  4. Issue #21's recovery flow sends the stalled motor a `reset`
     (zeroes `kickStartCount` in firmware), but the feedback trackers
     didn't know — next poll's delta calc saw a large drop and wrapped
     it into a huge spurious mod-256 delta. Fixed: both trackers are
     rebaselined (`_new_kickstart_tracker()`) right after
     `_handle_recovery_button()` returns, same place
     `sent_speed_left/right` already get reset.
  5. Device enumeration/open/capabilities-read in `_open_rumble_device()`
     were outside any `try/except` (only effect upload was guarded) —
     and the call site precedes `run()`'s own `try/finally`, so an
     exception there would have aborted the whole session uncleanly,
     contradicting the "vibration failures degrade silently" design.
     Fixed: wrapped per-device, with proper cleanup of any
     already-opened candidate before skipping it.
  6. **The early-warning threshold's own justification was wrong.**
     `STALL_WARN_THRESHOLD=3` was picked as "a bit over half" of what
     an old `STM32/CLAUDE.md` note called a 5-pulse kickstart budget —
     the actual current firmware (`KICKSTART_STUCK_LOWER_WINDOWS=4`..
     `UPPER_WINDOWS=6` in `main.c`, reconfirmed 2026-10-02) only allows
     3 pulses per episode, so threshold=3 meant the whole budget had to
     be used before warning at all, leaving almost no lead time before
     the confirmed-stall signal followed anyway. Addressed by
     tightening `STALL_POLL_INTERVAL_DEFAULT` (0.4s → 0.2s) rather than
     lowering the threshold — the Autor's explicit choice, closer to
     the firmware's own ~100ms-per-window granularity. (Only actually
     achieved once #1's resolution above restored real, non-alternated
     per-motor sampling — otherwise 0.2s with alternation was a no-op
     relative to the old 0.4s, see #1.)

  **First `--live` deploy confirmed clean (2026-10-02):** a real
  ~32s drive session (`joystick.log`/`watchdog.log` fetched and
  checked afterward) showed `stall-feedback vibration ready on
  /dev/input/event2 ('Logitech Gamepad F710')` — the evdev
  device-resolution + effect-upload path works end to end on real
  hardware, not just the earlier throwaway script. Both motors drove
  in both directions, zero WARNINGs/ERRORs, no timing gaps >0.5s
  anywhere (consistent with no real bus failure occurring). But
  `sys_error`/`kickstart` stayed at 0 the entire session — no real
  stall happened, so the actual trigger logic (both tiers) is still
  unexercised, same gap Issue #21 has. **`STALL_WARN_THRESHOLD` lowered
  3 → 2 the same day** (the Autor's choice, after confirming the known
  manual Mittelrast-positioning trick from Issue #21's testing doesn't
  reliably work for this either) — leaves at least one genuine
  kickstart attempt as real margin, also directly addresses Codex's
  finding #6 above better than the cadence change alone did. Two tests
  that had accidentally hardcoded assumptions about the old value of 3
  (not using the `STALL_WARN_THRESHOLD` constant) broke silently at
  this change and were fixed to be threshold-agnostic.

  **A real stall was reproduced live the same day (Mittelrast, same
  technique as Issue #21's earlier testing) — and found a genuine bug
  no code review had caught: the long rumble fired roughly every
  `RUMBLE_LONG_MS` (~2s) continuously, not once.** Root cause: the
  confirmed-stall check (`sys_error == STALL_TIM_ERR`) had no
  "already fired" gating, unlike the short rumble's `warned` flag —
  `sys_error` stays latched until an explicit `reset`, so once
  `rumble_busy_until` cleared, the very next eligible poll tick saw the
  same still-latched stall and fired again, every time. Confirmed via
  `joystick.log`: 5 `"confirmed stall -- long rumble"` lines ~2-7s
  apart while `sys_error=-65` held steady across 29 consecutive
  `status` reads. Fixed: `_new_kickstart_tracker()` gained a
  `long_fired` flag, set once "long" fires and cleared the moment
  `sys_error` stops being `STALL_TIM_ERR` (an explicit reset happened)
  — mirrors `warned`'s shape exactly. 2 new regression tests (fires
  once while latched; fires again after a genuinely new episode).

  **Re-deployed and tested again the same session — found a SECOND
  bug, a direct side effect of the first fix.** `joystick.log` showed
  the short rumble fire correctly once, but the long rumble never fired
  at all despite `sys_error=-65` staying latched for 2.9s+ afterward.
  Root cause: `long_fired` was set the moment the stall was merely
  *observed* (inside `_poll_stall_feedback()`), not once the rumble
  actually *played*. The very first observation of this stall landed
  while the short rumble was still busy-playing — `run()` correctly
  skipped firing "long" that tick (busy), but the tracker was already
  marked "already fired" regardless, silently dropping the alert for
  the rest of the episode. Fixed by splitting detection from
  acknowledgment: `_poll_stall_feedback()` now returns `(trigger,
  pending_long_trackers)` — a list of tracker(s) waiting for an
  acknowledged long alert — and `run()` itself sets `long_fired = True`
  only inside the branch where `_fire_rumble()` actually succeeds. A
  tick where firing is suppressed (still busy) leaves the tracker
  untouched, so the next tick retries correctly instead of having
  silently given up. 3 more regression tests (including one that
  explicitly does NOT acknowledge between two calls, confirming "long"
  is still offered again). **This second fix is not yet re-deployed/
  re-tested as of this writing** — see Issue #22 for current status.

  Like `pygame`, missing/non-functional `evdev` degrades silently (a
  logged WARNING, vibration disabled) rather than aborting the
  session — unlike `pygame`, this is a non-safety-critical UX feature,
  driving must keep working without it. Only active with `--live`
  (no real `status`/`rpm` data exists to poll in `--simulate`).

  Audio tone / LED / other feedback channels remain explicitly out of
  scope — Issue #22 deliberately left the channel open, vibration was
  just quickest to confirm feasible. Codex's third pass found no new
  functional defects, only wording precisions (now reflected above and
  in the module docstring: "200ms" is nominal, not a measured period;
  the threshold/cadence combination is still best-effort, not a
  guarantee; "~8s" is an approximation, not a hard client-side
  deadline). **Live-tested against a real stall (2026-10-02, see
  above)** — found and fixed two bugs in a row that code review missed
  (the `long_fired` gating bug, then a second bug the gating fix itself
  introduced); the second fix still needs its own live confirmation
  (re-deploy, provoke another real stall, watch for exactly one rumble
  not zero or a train of them) before this is considered settled. 27
  new/changed cases in `raspi/tests/test_joystick.py` across all rounds
  (341/341 total suite green as of the second fix) — see Issue #22 for
  the current, authoritative status rather than assuming this
  summary is fully up to date.

  Pure computation (`_compute_speeds`, `_apply_deadzone`, `_clamp`,
  `_is_confirmed`, `_ramp_down_both`, `_is_stalled`,
  `_update_kickstart_tracker`, `_poll_stall_feedback`,
  `_generate_gentle_sequence`, `_run_gentle_sequence`,
  `_handle_recovery_button`) is factored out of the pygame
  event loop specifically so it's unit-testable without real hardware
  — see `raspi/tests/test_joystick.py`. `pygame` itself is
  import-guarded (`try/except ImportError`, same pattern
  `motorcontrol.py` already uses for `readline`) since it isn't
  installable via pip on the Windows/Python-3.14 dev machine as of
  2026-09-21 (no prebuilt wheel yet) — confirmed present on the Pi
  (1.9.4.post1) via `ssh`. **Live-tested on real hardware 2026-09-21**:
  dead-man confirmation redesigned mid-session from periodic-button-
  repress to a unified "did the drive speed or LT change" check (LT
  turned out to be an analog axis, not a button) — verified first in
  `--simulate` (correct timeout, ramp values, auto-reconfirm), then
  `--live` (both motors rotated, direction logic consistent). See
  Issue #19 (closed) for the full write-up. Axis calibration (right
  stick, `--axis-forward 4`/`--axis-steer 3`/`--axis-lt 2`) captured in
  the module docstring; final left/right sign and `--left-dir`/
  `--right-dir` values are deliberately left for on-vehicle calibration.
- `validate_lin_stress.py` — LIN bus stress/soak test (Issue #24, built
  2026-09-22). Standalone, real hardware, not a pytest test case (see
  Test Suite Policy below), but `run()` takes injectable `sleep_fn`/
  `clock_fn` specifically so its own scheduling logic IS pytest-tested
  against a fake clock (`raspi/tests/test_validate_lin_stress.py`),
  without waiting the real 60s. Motivated by a real observation during
  Issue #19's live test: one motor took nearly a second to visibly
  start responding to a nonzero `speed` at the joystick's 500ms poll
  rate — discussed and mostly attributed to normal PI-controller
  torque-vs-error scaling at a low setpoint, but raised a second,
  separate question worth testing directly: does LIN bus traffic volume
  itself ever delay how quickly a command reaches the wire, since the
  watchdog serializes all bus access (its own background poll + every
  client command) through one lock?

  **`speed 0` deliberately, never a nonzero value** — exercises the
  real write path (sync/PID/data/checksum/echo-compare) under load
  without ever moving the motor, keeping this close to risk-free
  despite technically still being a `speed` command (one lightweight
  y/N prompt at the start, not a full pre-flight checklist).

  **Two independent, separately-parameterized cadences** — the whole
  point being to isolate which device's LIN implementation is the
  weaker link under load, not just stress everything at one rate
  together: `--tick-rate` (required, no default) drives the main
  battery every tick, for **both** motor instances: `speed <n> 0`,
  `rpm <n>`, `status <n>` (6 transactions/tick). `--secondary-tick-rate`
  (default 2.0s, deliberately decoupled from `--tick-rate`) drives
  `hal` (both motors) plus `current`/`errors` (the current sensor) —
  decoupled specifically because the current sensor's own onboard ADC
  averaging window is already ~1s (see `CURRENT_SAMPLE_INTERVAL`
  elsewhere in this file), so sampling it faster than that wouldn't
  reveal anything new regardless of how aggressive the main load is.
  Fixed 60s duration, not a CLI parameter — compare different rates by
  re-running the script with a different value (one confirmation = one
  run, same convention as `run_grid_row.py`), not an automatic sweep.

  `reset` for both motors as the very first commands (clean baseline).
  The current sensor has no reset verb at all (motor-only, see
  `watchdog/CLAUDE.md`'s `MOTOR_INSTANCE_VERBS`) — its "reset" here is
  just an initial `errors` read establishing this run's own starting
  point, same idea applied to `status`'s timeout/checksum counters for
  both motors (not assumed to already be exactly zero after `reset`).

  **Failure/degradation detection reuses existing tools rather than
  reinventing them**: a scheduling-lag WARNING is logged live if a tick
  can't be started on time (the previous batch's round-trip already
  exceeded the requested interval — degradation in its own right);
  before/after deltas on firmware-side counters (motor `status`'s
  timeout/checksum counts, current sensor's `errors` ring buffer) are
  printed in the end-of-run summary as the authoritative check,
  independent of whether the client noticed anything live; the full
  command/reply trace goes to `validate_lin_stress.log` as always, for
  `analyze_logs.py`/`/analyze-logs` to run over afterward the same way
  it already does for every other `raspi/` log.

  Prints CSV (`elapsed_ms,command,latency_ms,reply`) to stdout, one row
  per LIN command — same "stdout reserved for CSV" convention as
  `validate_speed.py`. The end-of-run summary goes to stderr so it
  doesn't pollute the CSV stream (and is also logged, not just printed,
  since a `... | tee run.csv` capture only gets stdout).

  **`--duration` (default 60.0s, added 2026-09-22):** longer runs (a
  10-minute soak was run the same day) can surface slow-onset
  degradation a 60s run wouldn't — no extra risk either way since
  `speed 0` never moves the motor regardless of how long it runs.

  **Live-tested extensively 2026-09-22** (Issue #24) — 0.5s/0.25s/
  0.1s/0.05s tick rates all clean (zero scheduling lag, zero firmware
  counter deltas), plus a 10-minute soak at 0.05s/0.2s, plus 0.03s
  deliberately crossing the theoretical floor (see this file's LIN
  Protocol Timing section) to confirm it — schedule fell behind exactly
  as predicted, with firmware counters still staying at zero throughout
  (a scheduling-infeasibility finding, not a comms failure). Two real
  bugs found and fixed live during this: `_is_ok_reply()`'s predecessor
  only recognized `"ret=0"`-style replies, flagging every successful
  bare-`"OK"` `speed`/`reset` reply as a false-positive warning; and
  `input()`'s own prompt argument writes to stdout regardless of this
  script's stderr convention, corrupting `run.csv`'s header line when
  piped through `tee` (prompt text now printed to stderr explicitly,
  `input()` called with no prompt of its own).
- `analyze_logs.py` — read-only static analysis over the four `.log`
  files above (built 2026-08-12, together with the `/analyze-logs`
  skill): flags unmatched `->` calls (the 2026-08-11 bus-hang
  signature), non-zero `ret` codes, calls exceeding a fixed latency
  threshold, `data=[...]` lengths that don't match `addresses.json`'s
  `bytes` field, `WARNING`/`ERROR` lines (via the log level field), and
  watchdog poll-loop cadence gaps. Not deployed to the Pi — runs
  locally against fetched log copies (e.g. in `runs/`), no consent
  needed. See its own docstring and `watchdog/CLAUDE.md`'s log-format
  section for the exact checks and line-format details.
- `watchdog/` — Independent safety barrier, runs as its own process
  separate from the rest, and is the sole LIN master (owns
  `/dev/ttyS0` — `control/` no longer does). See `watchdog/CLAUDE.md`
  for details, including `linbus.py` (the `Lin` class + command
  functions, moved there from `control/motorcontrol.py`).
- `mobile/` — the Pi-side phone/WLAN control subsystem (TCP control
  server, read-only log server, discovery, WLAN access point, APK
  download, commissioning). Built but not yet merged (branch
  `mobile-app-architecture` / PR #35); see `raspi/mobile/CLAUDE.md`
  and the root `CLAUDE.md`'s Mobile App section. It is **not** a new
  LIN master — `bridge.py` rides the existing watchdog over its IPC
  socket. **Deploys via its own `raspi/mobile/deploy.sh`/`deploy.ps1`
  into the `/home/pi/auto/mobile/` subdirectory**, not through
  `raspi/deploy.sh`'s flat file list — so the flat-directory
  `CLAUDE.md` name-collision gotcha above does not apply to
  `raspi/mobile/CLAUDE.md` (it lands in its own subfolder, if copied
  at all).


## LIN Protocol Timing

LIN on this hardware runs over a single-wire UART transceiver, which
echoes every transmitted byte back on RX. Every byte sent — sync, PID,
each data byte, checksum — must be followed by reading and discarding
that echo before sending the next byte, or the master falls out of sync
with the bus. `Lin.write()` and `Lin.read()` in `watchdog/linbus.py`
(moved there from `control/motorcontrol.py` during the sole-LIN-master
restructuring — see `watchdog/CLAUDE.md`) both do this correctly (write
one byte, read one byte, repeat) and are the only correct way to talk
to the bus. All command functions (`set_speed`, `set_pi`,
`get_hal`, `get_rpm`, `get_temp`), also in `linbus.py`, go through
these two methods — none of them should bypass `Lin.write()`/
`Lin.read()` with raw bulk `ser.write()` calls.

Earlier code (including the original `lincomm.py`'s `main()` CLI branches,
and an earlier version of this file's guidance) skipped the echo-read on
writes. That was wrong — it was inferred from an untested raw script, not
verified against real hardware, and contradicted `Lin.read()`'s own
(correct) pattern. Don't reintroduce a bulk-write-no-read shortcut.

**Verified against real hardware (2026-08-03):** both directions
confirmed working live via `watchdog.py --live` — `hal` (`Lin.read()`)
read the Hall sensors, and `speed` (`Lin.write()`) actually turned the
motor, with `rpm` (`Lin.read()`) reading plausible values while it
spun. `pi` (also `Lin.write()`, same code path as `speed`) not
separately tested but shares the exact same write logic. The echo/
parity/checksum handling in both `Lin.write()` and `Lin.read()` is now
real-hardware-confirmed, not just "best current understanding."

**Theoretical per-message wire time and a tick-rate floor estimate
(2026-09-22), worked out during Issue #24's LIN bus stress-test
investigation** — see that issue for the full empirical run history
this cross-checks against. `UART_BAUDRATE` is 19200; at 10 bits/byte
(start+8 data+stop) that's **0.52ms/byte** of pure wire time. Every
frame is sync+PID (2 header bytes) + payload + checksum (1 byte), so
total wire bytes = payload+3. Payload sizes from `addresses.json`:

| command | payload | frame bytes | wire time |
|---|---|---|---|
| `speed` (write) | 2 | 5 | 2.6ms |
| `rpm` | 2 | 5 | 2.6ms |
| `status` | 6 | 9 | 4.7ms |
| `hal` | 3 | 6 | 3.1ms |
| `current` | 4 | 7 | 3.65ms |
| `errors` | 8 | 11 | 5.7ms |

**Real observed per-command latencies (4.8-8.9ms typical, from Issue
#24's actual runs) sit consistently ~1.5-2x above this pure-wire
estimate** — attributed to the byte-by-byte write-then-read-echo
pattern above costing a separate Python/OS serial syscall pair per
byte, not the 19200 baud rate itself being the bottleneck. Scaling a
full `speed`+`rpm`+`status` battery on both motors (≈19.8ms pure wire
time) by that same overhead factor puts the real total around
**30-40ms**, suggesting a structural floor for any tight polling loop
(the watchdog's own background poll, a future joystick poll-rate
increase per Issue #23, etc.) somewhere around **0.03-0.04s** — below
that, a fixed-interval loop issuing a similar-sized command battery
can't physically keep up regardless of anything else.

**Confirmed empirically the same day (Issue #24):** 0.5s/0.25s/0.1s/
0.05s all clean (zero scheduling lag, zero firmware-side counter
deltas, latencies 4.8-8.9ms with no growth trend), including a 10-
minute soak at 0.05s/0.2s with the same clean result. **0.03s crosses
the estimated floor exactly as predicted** — the schedule falls behind
immediately and continuously (1674 real cycles fit into 60s instead of
the requested 2000, i.e. ~35.8ms/cycle actual — matching the 30-40ms
estimate closely), yet the firmware-side counters stayed at zero the
entire time. That distinction matters: **at 0.03s nothing on the bus
or in the firmware is actually failing — the requested schedule is
simply faster than physically achievable**, and the stress-test script
correctly detects and reports exactly that (a scheduling-lag WARNING)
rather than silently drifting or misreporting it as a comms error. The
real floor sits somewhere between 0.03s (falls behind) and 0.05s
(clean) — good enough precision for judging Issue #23's planned
500ms → 100ms joystick poll-rate reduction, which sits comfortably
above either bound.

## Open Points

- **`validate_speed.py`/`capture_step_response.py` silently swallow
  `ret!=0` reads** (2026-08-12, part of the bus-hang investigation — see
  `STM32/CLAUDE.md`'s Open Points): `_read_rpm()`/`_read_current()`'s
  regex just fails to match on a `None`/error reply, so the row prints
  literal `"None"` in the CSV instead of raising an alarm — easy to miss
  live, only visible on close inspection of the output afterward. See
  Issue #13.

## Test Suite Policy

**Any change to `control/` or `watchdog/` must have the test suite
(`pytest raspi/tests/`) run before the change is considered done** — see
`watchdog/CLAUDE.md`'s "Test Suite (Required on Every Change)" and
"Dry-Run Mode" sections for detail. Applies to
Claude Code too — don't deploy a change to either without running it.

**Test suite ≠ validation — don't conflate them.** The pytest suite
checks *code logic* against dry-run/mocks, no real hardware, no consent
needed, fast and repeatable. *Validation* checks whether the *real
system* (motor, firmware, LIN bus) actually behaves as assumed — needs
real hardware, falls under Motor Execution Consent below, isn't
automatable the same way. E.g. the speed-ramp validation sequence in
root `CLAUDE.md`'s Open Points is validation, not a test case that
belongs in `raspi/tests/`.

## Motor Execution Consent

**Never run motor-control code on the Pi (or trigger it remotely) without the
user's explicit, in-the-moment consent — no exceptions, no assuming
permission from an earlier approval.** Deploying/copying code to the Pi is
fine on request; *executing* anything that can command the motor (e.g.
`motorcontrol.py speed ...`) requires the user to explicitly say so first,
every time.

Code-level reinforcement of this, not a substitute for it: `watchdog.py`
defaults to dry-run (`DryRunLin`, no real bus access at all) unless
started with an explicit `--live` flag — see `watchdog/CLAUDE.md`'s
Dry-Run Mode section. Running `watchdog.py` without `--live` is safe
regardless of consent; running it *with* `--live` still needs consent
every time, the flag doesn't change that.

## Security Note

Never place or commit private keys, passwords, or `known_hosts` contents
in this folder — see `.gitignore` at the repo root.
