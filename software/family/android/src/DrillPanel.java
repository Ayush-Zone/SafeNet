package in.bitmesra.safenet;

import android.Manifest;
import android.app.AlertDialog;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.media.MediaPlayer;
import android.os.Build;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

/** Foreground drills. A phone-only preview never claims a laptop receipt. */
final class DrillPanel {
    private static final String CHANNEL = "safenet_visual_drills";
    private MediaPlayer player;
    private boolean soundEnabled;
    private final Button sound;
    private static final int SOS_ID = 11, RANGE_ID = 12;
    private static final int RED = 0xffb42343, AMBER = 0xff8b5100, TEAL = 0xff006b5c;
    private static final int INK = 0xff142947, MUTED = 0xff536885, BLUE = 0xff2159d9;
    private static final int[] METRES = {100, 150, 200, 500};
    private final MainActivity screen;
    private final NotificationManager notifications;
    private final TextView context, result, alert;
    private final Button sos, notify;
    private final LinearLayout distances;
    private final Button[] options = new Button[METRES.length];
    private boolean enabled, paired, pending, connected;
    private int selected;

    DrillPanel(MainActivity screen, LinearLayout parent) {
        this.screen = screen;
        notifications = screen.getSystemService(NotificationManager.class);
        NotificationChannel channel = new NotificationChannel(CHANNEL, "Safety drills", NotificationManager.IMPORTANCE_HIGH);
        channel.setDescription("Test SOS, laptop replies and simulated distance changes");
        channel.setSound(null, null);
        notifications.createNotificationChannel(channel);
        enabled = screen.getPreferences(0).getBoolean("testNotifications", false);
        LinearLayout card = new LinearLayout(screen);
        card.setOrientation(LinearLayout.VERTICAL);
        int pad = screen.dp(17);
        card.setPadding(pad, pad, pad, screen.dp(9));
        card.setBackground(screen.box(Color.WHITE, 0xffdae4f4, 20));
        screen.add(parent, card, 16);
        context = screen.text(card, "", 14, MUTED, 0, true);
        sos = screen.button(card, "Test SOS", 12);
        sos.setTextSize(22);
        sos.setMinHeight(screen.dp(64));
        sos.setBackground(screen.box(RED, 0, 16));
        sos.setOnClickListener(v -> confirm());
        alert = screen.text(card, "", 15, INK, 9, true);
        alert.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_ASSERTIVE);
        distances = new LinearLayout(screen);
        distances.setOrientation(LinearLayout.VERTICAL);
        screen.add(card, distances, 16);
        screen.text(distances, "Distance from a dummy point", 15, INK, 0, true);
        LinearLayout row = new LinearLayout(screen);
        screen.add(distances, row, 9);
        for (int i = 0; i < METRES.length; i++) {
            int distance = METRES[i];
            Button option = new Button(screen);
            option.setAllCaps(false);
            option.setTextSize(14);
            option.setTypeface(Typeface.DEFAULT_BOLD);
            option.setText(distance + " m");
            option.setPadding(0, screen.dp(5), 0, screen.dp(5));
            option.setMinHeight(screen.dp(49));
            option.setContentDescription(distance + " metres, " + level(distance));
            option.setOnClickListener(v -> {
                if (paired) screen.sendSample(distance);
                else sample(distance);
            });
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(0, -2, 1);
            if (i > 0) params.leftMargin = screen.dp(5);
            row.addView(option, params);
            options[i] = option;
        }
        result = screen.text(distances, "", 15, MUTED, 10, true);
        result.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        notify = screen.button(card, "", 4);
        notify.setBackgroundColor(Color.TRANSPARENT);
        notify.setTextColor(BLUE);
        notify.setGravity(Gravity.CENTER_VERTICAL | Gravity.START);
        notify.setPadding(0, 0, 0, 0);
        notify.setTextSize(14);
        notify.setOnClickListener(v -> {
            if (enabled && permitted()) {
                setNotifications(false);
            } else if (Build.VERSION.SDK_INT >= 33 && !screen.allowed(Manifest.permission.POST_NOTIFICATIONS)) {
                screen.requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 43);
            } else {
                setNotifications(true);
            }
        });
        soundEnabled = screen.getPreferences(0).getBoolean("alertSound", true);
        sound = screen.button(card, "", 4);
        sound.setOnClickListener(v -> {
            soundEnabled = !soundEnabled;
            screen.getPreferences(0).edit().putBoolean("alertSound", soundEnabled).apply();
            stopSound();
            if (soundEnabled) playSound();
        });
        refreshPermission();
        mode(false, false, true);
    }

    void stopSound() {
        if (player != null) {
            player.release();
            player = null;
        }
        sound.setText(soundEnabled ? "Alert sound on · Mute" : "Enable alert sound");
    }

    private void playSound() {
        if (!soundEnabled) return;
        stopSound();
        try {
            player = MediaPlayer.create(screen, R.raw.alert);
            if (player == null) throw new IllegalStateException();
            player.setOnCompletionListener(p -> { if (p == player) stopSound(); });
            player.setOnErrorListener((p, what, extra) -> {
                if (p == player) stopSound();
                return true;
            });
            player.start();
        } catch (RuntimeException error) {
            stopSound();
            android.widget.Toast.makeText(screen, "Alert sound unavailable", android.widget.Toast.LENGTH_SHORT).show();
        }
    }

    private boolean permitted() {
        return notifications.areNotificationsEnabled() &&
                notifications.getNotificationChannel(CHANNEL).getImportance() != NotificationManager.IMPORTANCE_NONE;
    }

    void setNotifications(boolean on) {
        enabled = on && permitted();
        screen.getPreferences(0).edit().putBoolean("testNotifications", enabled).apply();
        if (!enabled) notifications.cancelAll();
        refreshPermission();
        if (!enabled && !permitted()) {
            notify.setText("Blocked · Allow in app settings");
            android.widget.Toast.makeText(screen, "On-screen tests still work. Allow SafeNet notifications in Android settings.",
                    android.widget.Toast.LENGTH_LONG).show();
        }
    }

    void refreshPermission() {
        notify.setText(enabled && permitted() ? "Notifications on · Turn off" : "Enable test notifications");
    }

    private void post(int id, String title, String body) {
        if (!enabled || !permitted()) return;
        Intent open = new Intent(screen, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent tap = PendingIntent.getActivity(screen, 0, open, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Notification note = new Notification.Builder(screen, CHANNEL)
                .setSmallIcon(android.R.drawable.ic_dialog_alert)
                .setContentTitle("SafeNet test · " + title).setContentText(body)
                .setStyle(new Notification.BigTextStyle().bigText(body))
                .setContentIntent(tap).setAutoCancel(true).setTimeoutAfter(60000)
                .setVisibility(Notification.VISIBILITY_PRIVATE).build();
        try { notifications.notify(id, note); }
        catch (SecurityException denied) { setNotifications(false); }
    }

    void mode(boolean paired, boolean live, boolean connected) {
        stopSound();
        this.paired = paired;
        this.connected = connected;
        pending = false;
        selected = 0;
        notifications.cancelAll();
        context.setText(!paired ? "Phone only · Practice mode" : !connected ? "Pairing…" :
                live ? "Paired · GPS and SOS" : "Paired · Simulated distances");
        sos.setEnabled(connected);
        sos.setText("Test SOS");
        alert.setText(!paired ? "Local preview only. Pair below to reach your laptop." :
                connected ? "Sends a drill to the paired dashboard only." : "Waiting for laptop…");
        alert.setTextColor(MUTED);
        distances.setVisibility(live ? View.GONE : View.VISIBLE);
        result.setText("Choose a test distance");
        result.setTextColor(MUTED);
        updateOptions(connected);
    }

    void gpsOnly() {
        connected = false;
        sos.setEnabled(false);
        sos.setText("GPS only");
        context.setText("Paired · Location only");
        alert.setText("Use the updated local dashboard to test SOS.");
    }

    void updateOptions(boolean ready) {
        for (int i = 0; i < options.length; i++) {
            boolean active = METRES[i] == selected;
            int tint = colour(METRES[i]);
            options[i].setEnabled(ready);
            options[i].setSelected(active);
            options[i].setBackground(screen.box(active ? tint : 0xfff3f6fb, active ? tint : 0xffdbe4ef, 10));
            options[i].setTextColor(active ? Color.WHITE : tint);
        }
    }

    private static String level(int metres) {
        return metres <= 100 ? "Red zone" : metres < 200 ? "Caution" : "Normal";
    }
    private static int colour(int metres) {
        return metres <= 100 ? RED : metres < 200 ? AMBER : TEAL;
    }
    void sample(int metres) {
        boolean changed = selected == 0 || !level(selected).equals(level(metres));
        selected = metres;
        updateOptions(true);
        String summary = metres + " m · " + level(metres);
        result.setTextColor(colour(metres));
        result.setText(summary + (paired ? " · Laptop received" : " · Simulated"));
        if (changed) post(RANGE_ID, level(metres), metres + " m from a simulated campus point.");
        if (changed && !pending) {
            if (metres <= 100) playSound();
            else stopSound();
        }
    }

    private void confirm() {
        if (pending || !connected) return;
        final boolean toLaptop = paired;
        final int ticket = screen.sessionNumber();
        new AlertDialog.Builder(screen).setTitle(toLaptop ? "Send a test SOS?" : "Preview SOS on this phone?")
                .setMessage((toLaptop ? "Only the paired laptop will receive this test." : "This preview stays on your phone.")
                        + " Emergency services are not contacted.")
                .setNegativeButton("Cancel", null)
                .setPositiveButton(toLaptop ? "Send test SOS" : "Preview", (dialog, which) -> {
                    if (ticket != screen.sessionNumber() || !connected || pending) return;
                    playSound();
                    if (toLaptop) {
                        pending = true;
                        sos.setEnabled(false);
                        sos.setText("Sending SOS…");
                        alert.setText("Waiting for a receipt…");
                        screen.sendSos();
                    } else {
                        alert.setTextColor(RED);
                        alert.setText("SOS preview · Only on this phone");
                        post(SOS_ID, "SOS preview", "Phone-only drill. Pair a laptop to test delivery.");
                    }
                }).show();
    }

    void received() {
        sos.setText("SOS received by laptop");
        alert.setTextColor(RED);
        alert.setText("Waiting for dashboard acknowledgement…");
        post(SOS_ID, "SOS received by laptop", "Waiting for someone to acknowledge this drill.");
    }

    void acknowledged() {
        stopSound();
        pending = false;
        sos.setText("Test SOS");
        sos.setEnabled(true);
        alert.setTextColor(TEAL);
        alert.setText("✓  Test SOS acknowledged on dashboard");
        post(SOS_ID, "SOS acknowledged", "The dashboard acknowledged your drill.");
    }

    void unconfirmed() {
        alert.setTextColor(RED);
        alert.setText("Test ended without a confirmed SOS reply. Pair again to retry.");
    }
}
