package com.wellsenseiq.pilot.wellsenseiq_mobile;

import androidx.annotation.NonNull;

import io.flutter.embedding.android.FlutterActivity;
import io.flutter.embedding.engine.FlutterEngine;

/**
 * The pilot's only Android activity.
 *
 * <p>It registers one platform channel, {@code com.wellsenseiq.pilot/secure_store}, which the Dart
 * side uses to keep the rotating refresh cookie encrypted with an Android Keystore key. No other
 * native code exists in the pilot: there is no file picker, no background service, no broadcast
 * receiver and no write-enabled WebView.</p>
 */
public class MainActivity extends FlutterActivity {
    private SecureStoreChannel secureStore;

    @Override
    public void configureFlutterEngine(@NonNull FlutterEngine flutterEngine) {
        super.configureFlutterEngine(flutterEngine);
        secureStore = new SecureStoreChannel(getApplicationContext());
        secureStore.attach(flutterEngine.getDartExecutor().getBinaryMessenger());
    }

    @Override
    public void cleanUpFlutterEngine(@NonNull FlutterEngine flutterEngine) {
        if (secureStore != null) {
            secureStore.detach();
            secureStore = null;
        }
        super.cleanUpFlutterEngine(flutterEngine);
    }
}
