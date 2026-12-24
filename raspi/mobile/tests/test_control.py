import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from control_core import Config, Control, CLAIM, ARM, DRIVE, STOP, DISARMED, ARMED, STOPPING, FAULT


class Clock:
    now = 0.0
    def __call__(self):
        return self.now


@pytest.fixture
def setup():
    clock = Clock()
    control = Control(Config(), clock)
    control.connect("phone")
    control.receive("phone", bytes([CLAIM]))
    return control, clock


def packet(op, seq, forward=0, steer=0, held=False, limit=100):
    flags = (128 if held else 0) | limit if op == DRIVE else 0
    return struct.pack("<BIhhB", op, seq, forward, steer, flags)


def drive(setup):
    control, clock = setup
    control.receive("phone", packet(ARM, 1))
    control.receive("phone", packet(DRIVE, 2, 800, 200, True))
    assert control.tick() == (1200, 720)
    return control, clock


def test_cannot_drive_without_explicit_start(setup):
    control, _ = setup
    with pytest.raises(ValueError, match="Start"):
        control.receive("phone", packet(DRIVE, 1, 1000, held=True))
    assert control.tick() == (0, 0)


def test_stop_ramps_both_motors_proportionally_and_latches(setup):
    control, clock = drive(setup)
    control.receive("phone", packet(STOP, 3))
    clock.now = .5
    assert control.tick() == (600, 360)
    control.stop()  # repeating stop must not postpone reaching zero
    clock.now = 1.01
    assert control.tick() == (0, 0)
    assert control.state == DISARMED
    with pytest.raises(ValueError):
        control.receive("phone", packet(DRIVE, 4, 800, held=True))


def test_timeout_stops_without_any_more_client_messages(setup):
    control, clock = drive(setup)
    clock.now = .61
    control.tick()
    assert control.state == STOPPING and control.error == 1
    clock.now = 1.62
    assert control.tick() == (0, 0)


def test_disconnect_ramps_both_and_invalidates_session(setup):
    control, clock = drive(setup)
    control.disconnect("phone")
    clock.now = 1.1
    assert control.tick() == (0, 0)
    with pytest.raises(ValueError):
        control.receive("phone", packet(ARM, 3))


def test_release_deadman_stops(setup):
    control, _ = drive(setup)
    control.receive("phone", packet(DRIVE, 3, 800, held=False))
    assert control.state == STOPPING


def test_replayed_or_malformed_packet_does_not_refresh_timeout(setup):
    control, clock = drive(setup)
    clock.now = .5
    with pytest.raises(ValueError):
        control.receive("phone", packet(DRIVE, 2, 800, held=True))
    with pytest.raises(ValueError):
        control.receive("phone", packet(DRIVE, 3, 800, held=True) + b"\0")
    assert control.last_input == 0


def test_only_one_controlling_phone(setup):
    control, _ = setup
    with pytest.raises(ValueError, match="Another"):
        control.connect("other-phone")
    control.disconnect("other-phone")
    assert control.owner == "phone"


def test_observer_cannot_command_or_claim_twice():
    control = Control(Config(), Clock())
    with pytest.raises(ValueError, match="Not connected"):
        control.receive("stranger", bytes([CLAIM]))
    control.connect("phone")
    with pytest.raises(ValueError, match="Claim control first"):
        control.receive("phone", packet(ARM, 1))
    control.receive("phone", bytes([CLAIM]))
    with pytest.raises(ValueError, match="already claimed"):
        control.receive("phone", bytes([CLAIM]))


def test_fault_is_latched_and_never_ramps_a_stalled_motor(setup):
    control, _ = drive(setup)
    control.fault()
    assert control.tick() == (0, 0)
    control.stop()
    assert control.state == FAULT
    with pytest.raises(ValueError, match="latched"):
        control.receive("phone", packet(ARM, 3))


def test_unknown_mapping_cannot_enable_hardware():
    with pytest.raises(ValueError, match="verified"):
        Config(live=True)
    with pytest.raises(ValueError):
        Config(left=1, right=1)


def test_confirmed_wheel_direction_signs():
    control = Control(Config(left_dir='cw', right_dir='ccw'), Clock())
    assert control.mix(500, 0) == (600, -600)
    assert control.mix(-500, 0) == (-600, 600)


def test_speed_limit_also_applies_to_combined_steering(setup):
    control, _ = setup
    control.receive("phone", packet(ARM, 1))
    control.receive("phone", packet(DRIVE, 2, 1000, 1000, True, 60))
    assert control.tick() == (720, 0)


def test_status_is_20_bytes_version_2_and_drive_matches_golden_vector(setup):
    control, _ = setup
    assert len(control.status()) == 20
    values = struct.unpack("<BBBBhhIHH4x", control.status())
    assert values[:4] == (2, 0, 6, 0)  # version 2; simulation, claimed, ready
    assert packet(DRIVE, 1, 800, -200, True, 60).hex() == GOLDEN_DRIVE


# Shared with the Dart test.
GOLDEN_DRIVE = "0201000000200338ffbc"


def test_held_return_to_neutral_ramps_down_and_stays_armed(setup):
    # Codex P1 (PR #35): centring the stick with the dead-man held must not
    # jump from sustained speed straight to 0.
    control, clock = drive(setup)
    clock.now = .1
    control.receive("phone", packet(DRIVE, 3, 0, 0, True))
    clock.now = .35
    assert control.tick() == (900, 540)
    assert control.state == ARMED
    clock.now = .5  # keep the heartbeat alive with further neutral packets
    control.receive("phone", packet(DRIVE, 4, 0, 0, True))
    clock.now = .6
    assert control.tick() == (600, 360)  # re-sent neutral must not restart the ramp
    clock.now = 1.0
    control.receive("phone", packet(DRIVE, 5, 0, 0, True))
    clock.now = 1.11
    assert control.tick() == (0, 0)
    assert control.state == ARMED and control.error == 0


def test_held_neutral_coast_resumes_driving_without_new_start(setup):
    control, clock = drive(setup)
    control.receive("phone", packet(DRIVE, 3, 0, 0, True))
    clock.now = .5
    assert control.tick() == (600, 360)
    control.receive("phone", packet(DRIVE, 4, 800, 200, True))
    assert control.tick() == (1200, 720)
    assert control.state == ARMED


def _coast_from_full_speed(setup):
    """Drive at (1200, 720), centre the stick at t=0: coast ends at t=1.0."""
    control, clock = drive(setup)
    control.receive("phone", packet(DRIVE, 3, 0, 0, True))
    assert control.coast_started == 0.0
    return control, clock


def _release(control):
    control.receive("phone", packet(DRIVE, 4, 0, 0, False))


def _stop_button(control):
    control.receive("phone", packet(STOP, 4))


def _disconnect(control):
    control.disconnect("phone")


@pytest.mark.parametrize("event", [_release, _stop_button, _disconnect])
def test_stop_during_coast_keeps_original_ramp_end(setup, event):
    # Codex P1 on 850afb2: stopping mid-coast must not restart the full ramp.
    control, clock = _coast_from_full_speed(setup)
    clock.now = .5
    event(control)
    assert control.state == STOPPING
    assert control.tick() == (600, 360)  # same curve as the coast ramp
    clock.now = .8
    control.stop()  # a repeated stop must not move the end point
    assert control.tick() == (240, 144)
    clock.now = 1.0  # original coast end
    assert control.tick() == (0, 0)
    assert control.state == DISARMED


def test_heartbeat_loss_during_coast_keeps_original_ramp_end(setup):
    control, clock = _coast_from_full_speed(setup)
    clock.now = .7  # > heartbeat_s (0.6 s) after the last packet at t=0
    assert control.tick() == (360, 216)
    assert control.state == STOPPING and control.error == 1
    clock.now = 1.0
    assert control.tick() == (0, 0)
    assert control.state == DISARMED


@pytest.mark.parametrize("event", [_release, _stop_button])
def test_stop_during_coast_requires_new_start(setup, event):
    control, clock = _coast_from_full_speed(setup)
    clock.now = .5
    event(control)
    clock.now = 1.0
    control.tick()
    with pytest.raises(ValueError, match="Start"):
        control.receive("phone", packet(DRIVE, 5, 800, held=True))


def test_disconnect_during_coast_requires_new_claim_and_start(setup):
    control, clock = _coast_from_full_speed(setup)
    clock.now = .5
    control.disconnect("phone")
    clock.now = 1.0
    assert control.tick() == (0, 0)
    control.connect("phone")
    control.receive("phone", bytes([CLAIM]))
    with pytest.raises(ValueError, match="Start"):
        control.receive("phone", packet(DRIVE, 1, 800, held=True))


@pytest.mark.parametrize("fail", [lambda c: c.fault(), lambda c: c.unavailable(4)])
def test_fault_during_coast_zeroes_both_outputs_at_once(setup, fail):
    control, clock = _coast_from_full_speed(setup)
    clock.now = .5
    fail(control)
    assert control.output == (0, 0)
    assert control.tick() == (0, 0)
    assert control.coast_started is None
    clock.now = .7
    assert control.tick() == (0, 0)


def test_boost_to_reduced_limit_at_constant_stick_follows_directly(setup):
    # App boost: 100 % for 1.5 s after leaving neutral, then the reduced limit.
    control, clock = setup
    control.receive("phone", packet(ARM, 1))
    control.receive("phone", packet(DRIVE, 2, 1000, 0, True, limit=100))
    assert control.tick() == (1200, 1200)
    clock.now = .2
    control.receive("phone", packet(DRIVE, 3, 1000, 0, True, limit=60))
    assert control.tick() == (720, 720)  # new nonzero target: no coast
    assert control.coast_started is None and control.state == ARMED


def test_deadzone_boundary_500_drives_499_coasts(setup):
    control, clock = drive(setup)
    control.receive("phone", packet(DRIVE, 3, 417, 0, True))  # 500.4 -> 500 rpm
    assert control.tick() == (500, 500)
    assert control.coast_started is None
    control.receive("phone", packet(DRIVE, 4, 416, 0, True))  # 499.2 -> 499 -> 0
    assert control.coast_started == 0.0
    clock.now = .5
    assert control.tick() == (250, 250)  # ramps from (500, 500)
    assert control.state == ARMED


def test_boost_drop_into_deadzone_at_constant_stick_coasts_to_zero(setup):
    # Boost 100 % -> 50 % at constant stick: 600 rpm becomes 300 rpm, which is
    # inside the 500 rpm deadzone, so both motors must coast down, still ARMED.
    control, clock = setup
    control.receive("phone", packet(ARM, 1))
    control.receive("phone", packet(DRIVE, 2, 500, 0, True, limit=100))
    assert control.tick() == (600, 600)
    clock.now = .2
    control.receive("phone", packet(DRIVE, 3, 500, 0, True, limit=50))
    assert control.target == (0, 0) and control.coast_started == .2
    clock.now = .7
    assert control.tick() == (300, 300)
    control.receive("phone", packet(DRIVE, 4, 500, 0, True, limit=50))  # heartbeat
    clock.now = 1.25
    assert control.tick() == (0, 0)
    assert control.state == ARMED and control.coast_started is None


def test_unavailable_then_available_still_requires_start(setup):
    control, clock = drive(setup)
    control.unavailable(4)
    control.available()
    assert control.ready and control.state == DISARMED
    with pytest.raises(ValueError, match="Start"):
        control.receive("phone", packet(DRIVE, 3, 800, held=True))
    control.receive("phone", packet(ARM, 4))  # only a new Start re-enables driving
    control.receive("phone", packet(DRIVE, 5, 800, 200, True))
    assert control.tick() == (1200, 720)


def test_fault_keeps_start_blocked_even_after_available(setup):
    control, clock = drive(setup)
    control.fault()
    control.available()
    with pytest.raises(ValueError, match="Fault is latched"):
        control.receive("phone", packet(ARM, 3))
    with pytest.raises(ValueError, match="Start"):
        control.receive("phone", packet(DRIVE, 4, 800, held=True))
    assert control.tick() == (0, 0) and control.state == FAULT


def test_one_motor_in_deadzone_follows_target_without_coast(setup):
    # Coast only when mix() is zero for both motors.
    # OPEN P2 (Codex review of PR #35, decide before vehicle driving): when
    # steering puts one wheel inside the deadzone, that wheel jumps from
    # 720 rpm straight to 0 while the other keeps 780 rpm -- the existing
    # mixing logic, but it can cause a steering jerk. Whether/how fast that
    # wheel should ramp down is a separate decision; this test pins today's
    # behaviour until then.
    control, clock = drive(setup)
    control.receive("phone", packet(DRIVE, 3, 500, 150, True))  # left 780, right 420 -> 0
    assert control.tick() == (780, 0)
    assert control.coast_started is None and control.state == ARMED


def test_start_discards_a_stale_coast_ramp(setup):
    control, clock = drive(setup)
    control.receive("phone", packet(DRIVE, 3, 0, 0, True))
    control.receive("phone", packet(STOP, 4))
    clock.now = 1.1
    assert control.tick() == (0, 0)
    control.receive("phone", packet(ARM, 5))
    assert control.tick() == (0, 0)
    assert control.coast_started is None
