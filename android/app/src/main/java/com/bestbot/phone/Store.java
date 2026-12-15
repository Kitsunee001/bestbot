package com.bestbot.phone;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import java.nio.charset.StandardCharsets;
import java.security.KeyStore;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** Settings, with the Capital.com credentials encrypted by a key that never leaves the phone's keystore. */
final class Store {
    static final String KEY = "api_key", LOGIN = "login", PASSWORD = "api_password";
    private static final String ALIAS = "bestbot-credentials";

    static SharedPreferences prefs(Context c) {
        return c.getSharedPreferences("bestbot", Context.MODE_PRIVATE);
    }

    static boolean auto(Context c) { return prefs(c).getBoolean("auto", false); }

    static boolean live(Context c) { return prefs(c).getBoolean("live", false); }

    static boolean hasCredentials(Context c) {
        SharedPreferences p = prefs(c);
        return p.contains(KEY) && p.contains(LOGIN) && p.contains(PASSWORD);
    }

    static void putSecret(Context c, String name, String value) throws Exception {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, key());
        byte[] data = cipher.doFinal(value.getBytes(StandardCharsets.UTF_8));
        String blob = Base64.encodeToString(cipher.getIV(), Base64.NO_WRAP) + ":" + Base64.encodeToString(data, Base64.NO_WRAP);
        prefs(c).edit().putString(name, blob).apply();
    }

    static String getSecret(Context c, String name) throws Exception {
        String blob = prefs(c).getString(name, null);
        if (blob == null) return "";
        String[] parts = blob.split(":", 2);
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128, Base64.decode(parts[0], Base64.NO_WRAP)));
        return new String(cipher.doFinal(Base64.decode(parts[1], Base64.NO_WRAP)), StandardCharsets.UTF_8);
    }

    private static SecretKey key() throws Exception {
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        if (!ks.containsAlias(ALIAS)) {
            KeyGenerator g = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
            g.init(new KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .build());
            return g.generateKey();
        }
        return (SecretKey) ks.getKey(ALIAS, null);
    }

    private Store() {}
}
