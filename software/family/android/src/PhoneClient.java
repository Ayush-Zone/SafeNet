package in.bitmesra.safenet;

import java.io.DataInputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.Proxy;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.Arrays;
import java.util.Locale;
import javax.crypto.Cipher;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;

/** Single-use pairing secret. Requests and receipts are encrypted before HTTP. */
final class PhoneClient {
    private final URL endpoint;
    private final SecretKeySpec key;
    private final SecureRandom random = new SecureRandom();

    static boolean privateHost(String host) {
        if (!host.matches("(?:[0-9]{1,3}\\.){3}[0-9]{1,3}")) return false;
        String[] bytes = host.split("\\.");
        for (String b : bytes)
            if (Integer.parseInt(b) > 255 || (b.length() > 1 && b.startsWith("0"))) return false;
        int a = Integer.parseInt(bytes[0]), b = Integer.parseInt(bytes[1]);
        return a == 10 || (a == 172 && b >= 16 && b <= 31) || (a == 192 && b == 168);
    }

    PhoneClient(String host, String code) throws Exception {
        if (!privateHost(host) && !host.equals("127.0.0.1")) throw new IllegalArgumentException();
        endpoint = new URL("http", host, 8765, "/phone");
        key = new SecretKeySpec(hash(code.getBytes(StandardCharsets.US_ASCII)), "AES");
    }

    private static byte[] hash(byte[] data) throws GeneralSecurityException {
        return MessageDigest.getInstance("SHA-256").digest(data);
    }

    private Cipher cipher(int mode, byte[] nonce, String label) throws GeneralSecurityException {
        Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
        c.init(mode, key, new GCMParameterSpec(128, nonce));
        c.updateAAD(label.getBytes(StandardCharsets.US_ASCII));
        return c;
    }

    void send(String action, double lat, double lon, float accuracy, long timestamp) throws Exception {
        String json = String.format(Locale.ROOT,
            "{\"action\":\"%s\",\"latitude\":%.8f,\"longitude\":%.8f,\"accuracy_m\":%.2f,\"timestamp\":%d}",
            action, lat, lon, accuracy, timestamp);
        exchange(json, false);
    }

    boolean supportsDrills() throws Exception {
        try {
            control("check", 0, 0);
            return true;
        } catch (IllegalArgumentException | SecurityException unsupported) {
            // Old receivers and older dashboard tabs still support the GPS path.
            return false;
        }
    }

    // Test controls carry no GPS coordinates. The response binds the SOS state
    // to this exact encrypted request, including its original event timestamp.
    int control(String action, long timestamp, int metres) throws Exception {
        if (!action.matches("practice|distance|sos|check")) throw new IllegalArgumentException();
        String json = String.format(Locale.ROOT,
                "{\"action\":\"%s\",\"timestamp\":%d,\"metres\":%d}", action, timestamp, metres);
        return exchange(json, true);
    }

    private int exchange(String json, boolean control) throws Exception {
        byte[] nonce = new byte[12];
        random.nextBytes(nonce);
        byte[] encrypted = cipher(Cipher.ENCRYPT_MODE, nonce, "SafeNet fix v1")
                .doFinal(json.getBytes(StandardCharsets.UTF_8));
        byte[] body = Arrays.copyOf(nonce, nonce.length + encrypted.length);
        System.arraycopy(encrypted, 0, body, nonce.length, encrypted.length);
        HttpURLConnection conn = (HttpURLConnection) endpoint.openConnection(Proxy.NO_PROXY);
        try {
            conn.setConnectTimeout(3500);
            conn.setReadTimeout(3500);
            conn.setInstanceFollowRedirects(false);
            conn.setUseCaches(false);
            conn.setRequestMethod("POST");
            conn.setDoOutput(true);
            conn.setRequestProperty("Content-Type", "application/octet-stream");
            conn.setFixedLengthStreamingMode(body.length);
            try (OutputStream out = conn.getOutputStream()) { out.write(body); }
            int status = conn.getResponseCode();
            if (status == 403) throw new SecurityException("Pair again");
            if (status == 400) throw new IllegalArgumentException("Check device time");
            if (status != 200) throw new IOException();
            byte[] ackNonce = new byte[12], ack = new byte[control ? 49 : 48];
            try (DataInputStream in = new DataInputStream(conn.getInputStream())) {
                in.readFully(ackNonce);
                in.readFully(ack);
            }
            byte[] receipt = cipher(Cipher.DECRYPT_MODE, ackNonce, "SafeNet ack v1").doFinal(ack);
            if (!MessageDigest.isEqual(hash(body), Arrays.copyOf(receipt, 32))) throw new SecurityException();
            return control ? receipt[32] : 0;
        } finally { conn.disconnect(); }
    }
}
