import 'dart:async';
import 'package:flutter/widgets.dart';
import '../models/gamepad_event.dart';
import '../services/gamepad_service.dart';
import '../services/vehicle_link.dart';

/// Drive packets after leaving neutral that run at 100 % speed limit, so the
/// motors break away: the controllers shut down if the wheels do not turn
/// within ~1.5 s, and a low limit cannot overcome the static friction.
const startBoostTicks = 15; // x 100 ms

/// Arming, the 100 ms drive heartbeat and every app-side safety stop.
/// Lives exactly as long as the drive screen.
class DriveController extends ChangeNotifier with WidgetsBindingObserver {
  DriveController({required this.link, Stream<GamepadEvent>? gamepad}) {
    WidgetsBinding.instance.addObserver(this);
    link.addListener(_onLink);
    _gamepad = (gamepad ?? gamepadEvents()).listen(
      _onGamepad,
      onError: (Object _) {
        if (useGamepad) unawaited(stop());
      },
    );
    _timer = Timer.periodic(const Duration(milliseconds: 100), (_) => _tick());
  }

  final VehicleLink link;
  late final Timer _timer;
  late final StreamSubscription<GamepadEvent> _gamepad;
  bool armed = false, held = false, useGamepad = false, stopping = false;
  double forward = 0, steer = 0, limit = 0.6;
  String controllerName = 'Kein Controller';
  bool _suspended = false, _disposed = false, _background = false;
  int _idleTicks = 0, _boostTicks = 0;
  bool _moving = false;

  /// True while the start boost overrides [limit].
  bool get boosting => _boostTicks > 0;

  bool get canStart {
    final status = link.status;
    return !(armed ||
        stopping ||
        held ||
        _suspended ||
        _background ||
        status?.ready != true ||
        status?.state == 2 ||
        status?.state == 3);
  }

  void _notify() {
    if (!_disposed) notifyListeners();
  }

  void _onLink() {
    if (!link.connected || link.status?.state != 1) {
      armed = false;
      held = false;
      forward = steer = 0;
    }
    _notify();
  }

  /// Touch joystick input; a cancelled gesture (`active == false`) stops.
  void setJoystick(double f, double s, bool active) {
    final wasHeld = held;
    forward = f;
    steer = s;
    held = active;
    _notify();
    if (!active && wasHeld && armed) unawaited(stop());
  }

  void _onGamepad(GamepadEvent event) {
    if (_disposed) return;
    controllerName = event.name;
    _notify();
    if (!useGamepad || _suspended) return;
    if (event.stop || !event.connected) {
      unawaited(stop());
      return;
    }
    final f = event.forward, s = event.steer;
    if (event.start && f.abs() < .08 && s.abs() < .08) {
      unawaited(start());
      return;
    }
    // A spring-centred controller retains the last non-neutral setpoint too.
    if (armed && (f.abs() >= .08 || s.abs() >= .08)) setJoystick(f, s, true);
  }

  Future<void> setUseGamepad(bool value) async {
    await stop();
    useGamepad = value;
    _notify();
  }

  void setLimit(double value) {
    if (armed) return;
    limit = value;
    _notify();
  }

  Future<void> start() async {
    if (_background ||
        !link.connected ||
        held ||
        forward.abs() > .08 ||
        steer.abs() > .08 ||
        stopping ||
        _suspended ||
        link.status?.ready != true) {
      return;
    }
    final ok = await link.send(1);
    if (!_disposed &&
        ok &&
        !stopping &&
        !_suspended &&
        !_background &&
        link.connected) {
      armed = true;
      _notify();
    }
  }

  Future<void> stop() async {
    if (_disposed || stopping) return;
    armed = false;
    held = false;
    forward = steer = 0;
    _resetBoost();
    stopping = true;
    _notify();
    await _sendStop();
    stopping = false;
    _notify();
  }

  /// Do not queue drive packets behind a stalled radio. Stop follows at most
  /// one in-flight write; if it cannot be delivered, closing the socket makes
  /// the Pi stop instead.
  Future<void> _sendStop({bool release = false}) async {
    final session = link.generation;
    final deadline = DateTime.now().add(const Duration(milliseconds: 550));
    while (link.busy && DateTime.now().isBefore(deadline)) {
      await Future<void>.delayed(const Duration(milliseconds: 20));
    }
    if (session != link.generation || !link.connected) return;
    final stopped = !link.busy && await link.send(3);
    if (session == link.generation && (!stopped || release)) {
      await link.disconnect();
    }
  }

  /// Stops and blocks starting while another screen (logs, shell) covers the
  /// drive screen, so a gamepad cannot arm the vehicle out of sight.
  Future<T?> suspendWhile<T>(Future<T?> Function() covered) async {
    _suspended = true;
    await stop();
    try {
      return await covered();
    } finally {
      _suspended = false;
      _notify();
    }
  }

  void _resetBoost() {
    _boostTicks = 0;
    _moving = false;
  }

  void _tick() {
    if (!link.connected || stopping || _background) return;
    if (!armed) {
      _resetBoost();
      // A v2 STOP renews the idle session without authorizing motion.
      if (++_idleTicks >= 10 && !link.busy) {
        _idleTicks = 0;
        unawaited(link.send(3));
      }
      return;
    }
    _idleTicks = 0;
    final now = DateTime.now();
    if (link.lastStatus == null ||
        now.difference(link.lastStatus!).inMilliseconds > 1000) {
      unawaited(stop());
      return;
    }
    // Every departure from neutral (also after the stick returned there)
    // starts a fresh boost; the stick's direction and deflection are kept.
    final moving = forward.abs() >= .08 || steer.abs() >= .08;
    if (!moving) {
      _boostTicks = 0;
    } else if (!_moving) {
      _boostTicks = startBoostTicks;
    }
    _moving = moving;
    final boost = _boostTicks > 0;
    if (boost) --_boostTicks;
    unawaited(
      link.send(
        2,
        forward: (forward * 1000).round(),
        steer: (steer * 1000).round(),
        held: held,
        speedLimit: boost ? 100 : (limit * 100).round(),
      ),
    );
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _background = state != AppLifecycleState.resumed;
    if (state == AppLifecycleState.inactive) {
      unawaited(stop());
    } else if (_background) {
      // Do not wait for an ACK: the OS may suspend timers immediately.
      armed = held = false;
      forward = steer = 0;
      if (link.connected || link.connecting) unawaited(link.disconnect());
    }
    _notify();
  }

  @override
  void dispose() {
    _disposed = true;
    _timer.cancel();
    WidgetsBinding.instance.removeObserver(this);
    unawaited(_gamepad.cancel());
    link.removeListener(_onLink);
    // The link outlives this screen; never leave the Pi armed behind it, even
    // when a drive packet is still in flight.
    if (link.connected) {
      if (armed) {
        unawaited(_sendStop(release: true));
      } else {
        unawaited(link.disconnect());
      }
    }
    super.dispose();
  }
}
