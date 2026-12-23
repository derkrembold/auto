import 'package:shared_preferences/shared_preferences.dart';

abstract interface class KnownHosts {
  Future<String?> lookup(String host);
  Future<void> pin(String host, String fingerprint);
  Future<void> forget(String host);
}

class StoredKnownHosts implements KnownHosts {
  final _prefs = SharedPreferencesAsync();
  String _key(String host) => 'ssh.hostkey.$host';

  @override
  Future<String?> lookup(String host) => _prefs.getString(_key(host));

  @override
  Future<void> pin(String host, String fingerprint) =>
      _prefs.setString(_key(host), fingerprint);

  @override
  Future<void> forget(String host) => _prefs.remove(_key(host));
}
