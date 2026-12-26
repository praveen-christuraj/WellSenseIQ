/// Where the encrypted refresh cookie lives between app launches.
///
/// The access token is never persisted (it stays in memory for the life of the
/// process). Only the refresh cookie is stored, and on Android it is encrypted
/// with an Android Keystore key before it reaches
/// `SharedPreferences` (see `android/app/src/main/java/.../SecureStoreChannel.java`).
/// Requests, bodies and cookie values are never written to a log.
library;

import 'dart:convert';

import 'package:flutter/services.dart';

abstract class CredentialStore {
  Future<String?> read();
  Future<void> write(String payload);
  Future<void> clear();
}

/// Used by tests and by fixture mode, where no credential is ever kept.
class MemoryCredentialStore implements CredentialStore {
  String? _payload;

  @override
  Future<String?> read() async => _payload;

  @override
  Future<void> write(String payload) async {
    _payload = payload;
  }

  @override
  Future<void> clear() async {
    _payload = null;
  }
}

/// Android Keystore-backed storage through a platform channel owned by this
/// repository (no third-party plugin). The channel payload is the JSON of the
/// cookie jar; the platform encrypts it with AES-GCM and a non-exportable key.
class PlatformCredentialStore implements CredentialStore {
  const PlatformCredentialStore();

  static const MethodChannel channel = MethodChannel('com.wellsenseiq.pilot/secure_store');

  @override
  Future<String?> read() async {
    try {
      final value = await channel.invokeMethod<String>('read');
      if (value == null || value.isEmpty) {
        return null;
      }
      return value;
    } on MissingPluginException {
      return null;
    } on PlatformException {
      return null;
    }
  }

  @override
  Future<void> write(String payload) async {
    try {
      await channel.invokeMethod<void>('write', <String, Object?>{'value': payload});
    } on MissingPluginException {
      return;
    } on PlatformException {
      // A storage failure must not leave a rotated cookie unsaved silently: the
      // caller clears the session when persistence fails.
      rethrow;
    }
  }

  @override
  Future<void> clear() async {
    try {
      await channel.invokeMethod<void>('clear');
    } on MissingPluginException {
      return;
    } on PlatformException {
      return;
    }
  }

  /// True when the platform side answered, used by the diagnostics line.
  static Future<bool> isAvailable() async {
    try {
      final value = await channel.invokeMethod<bool>('available');
      return value ?? false;
    } on MissingPluginException {
      return false;
    } on PlatformException {
      return false;
    }
  }

  static String encodePayload(Map<String, dynamic> value) => jsonEncode(value);
}
