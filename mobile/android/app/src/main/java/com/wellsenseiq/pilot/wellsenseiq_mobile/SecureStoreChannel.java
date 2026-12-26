package com.wellsenseiq.pilot.wellsenseiq_mobile;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import androidx.annotation.NonNull;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.Key;
import java.security.KeyStore;
import java.security.SecureRandom;
import java.util.Arrays;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

import io.flutter.plugin.common.BinaryMessenger;
import io.flutter.plugin.common.MethodCall;
import io.flutter.plugin.common.MethodChannel;

/**
 * Encrypted storage for the rotating refresh cookie.
 *
 * <p>The plaintext cookie never reaches disk: it is encrypted with a non-exportable AES-256-GCM key
 * held in the Android Keystore, and only the IV plus ciphertext are written to
 * {@code SharedPreferences}. {@code commit()} is used (not {@code apply()}) so the Dart side's
 * awaited write really has reached disk before a waiting request is released, which is what stops a
 * process interruption from resurrecting a spent refresh token.</p>
 *
 * <p>This is the only native code in the pilot. It deliberately implements no business logic.</p>
 */
final class SecureStoreChannel implements MethodChannel.MethodCallHandler {
    private static final String CHANNEL = "com.wellsenseiq.pilot/secure_store";
    private static final String KEY_ALIAS = "wellsenseiq.pilot.secure_store";
    private static final String PREFS_NAME = "wellsenseiq_pilot_secure";
    private static final String PREF_KEY = "refresh_cookie";
    private static final String TRANSFORMATION = "AES/GCM/NoPadding";
    private static final String ANDROID_KEYSTORE = "AndroidKeyStore";
    private static final int GCM_TAG_BITS = 128;
    private static final int IV_BYTES = 12;

    private final Context context;
    private final SecureRandom random = new SecureRandom();
    private MethodChannel channel;

    SecureStoreChannel(Context context) {
        this.context = context;
    }

    void attach(BinaryMessenger messenger) {
        channel = new MethodChannel(messenger, CHANNEL);
        channel.setMethodCallHandler(this);
    }

    void detach() {
        if (channel != null) {
            channel.setMethodCallHandler(null);
            channel = null;
        }
    }

    @Override
    public void onMethodCall(@NonNull MethodCall call, @NonNull MethodChannel.Result result) {
        try {
            switch (call.method) {
                case "available":
                    result.success(true);
                    break;
                case "read":
                    result.success(read());
                    break;
                case "write": {
                    Object value = call.argument("value");
                    if (!(value instanceof String)) {
                        result.error("bad_argument", "value must be a string", null);
                        return;
                    }
                    write((String) value);
                    result.success(null);
                    break;
                }
                case "clear":
                    clear();
                    result.success(null);
                    break;
                default:
                    result.notImplemented();
                    break;
            }
        } catch (GeneralSecurityException | IOException | RuntimeException error) {
            // The Dart side treats a storage failure as "not persisted" and asks for a fresh
            // sign-in rather than pretending the credential is safe.
            result.error("secure_store_error", error.getClass().getSimpleName(), null);
        }
    }

    private String read() throws IOException {
        SharedPreferences preferences = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
        String stored = preferences.getString(PREF_KEY, null);
        if (stored == null || stored.isEmpty()) {
            return null;
        }
        try {
            byte[] payload = Base64.decode(stored, Base64.NO_WRAP);
            if (payload.length <= IV_BYTES) {
                clear();
                return null;
            }
            byte[] iv = Arrays.copyOfRange(payload, 0, IV_BYTES);
            byte[] cipherText = Arrays.copyOfRange(payload, IV_BYTES, payload.length);
            Cipher cipher = Cipher.getInstance(TRANSFORMATION);
            cipher.init(Cipher.DECRYPT_MODE, getOrCreateKey(), new GCMParameterSpec(GCM_TAG_BITS, iv));
            return new String(cipher.doFinal(cipherText), StandardCharsets.UTF_8);
        } catch (GeneralSecurityException | IllegalArgumentException error) {
            // A cleared Keystore or a corrupted preference must not loop: drop it.
            clear();
            return null;
        }
    }

    private void write(String value) throws GeneralSecurityException, IOException {
        byte[] iv = new byte[IV_BYTES];
        random.nextBytes(iv);
        Cipher cipher = Cipher.getInstance(TRANSFORMATION);
        cipher.init(Cipher.ENCRYPT_MODE, getOrCreateKey(), new GCMParameterSpec(GCM_TAG_BITS, iv));
        byte[] cipherText = cipher.doFinal(value.getBytes(StandardCharsets.UTF_8));
        byte[] payload = new byte[iv.length + cipherText.length];
        System.arraycopy(iv, 0, payload, 0, iv.length);
        System.arraycopy(cipherText, 0, payload, iv.length, cipherText.length);
        boolean stored = context
                .getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
                .edit()
                .putString(PREF_KEY, Base64.encodeToString(payload, Base64.NO_WRAP))
                .commit();
        if (!stored) {
            throw new IOException("The encrypted credential could not be persisted");
        }
    }

    private void clear() {
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE).edit().remove(PREF_KEY).commit();
    }

    private SecretKey getOrCreateKey() throws GeneralSecurityException, IOException {
        KeyStore keyStore = KeyStore.getInstance(ANDROID_KEYSTORE);
        keyStore.load(null);
        Key existing = keyStore.getKey(KEY_ALIAS, null);
        if (existing instanceof SecretKey) {
            return (SecretKey) existing;
        }
        KeyGenerator generator =
                KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, ANDROID_KEYSTORE);
        generator.init(new KeyGenParameterSpec.Builder(
                        KEY_ALIAS, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .setUserAuthenticationRequired(false)
                .build());
        return generator.generateKey();
    }
}
