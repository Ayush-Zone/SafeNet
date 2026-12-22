package in.bitmesra.safenet;

import android.Manifest;
import android.app.Activity;
import android.content.Context;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.text.InputFilter;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.view.inputmethod.InputMethodManager;
import android.widget.*;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Foreground laptop link with separate simulated and real GPS sessions. */
public final class MainActivity extends Activity implements LocationListener {
    private static final int INK=0xff142947, MUTED=0xff536885, BLUE=0xff2159d9,
            TEAL=0xff00796b, RED=0xffb42343, BG=0xfff2f6fc;
    private final ExecutorService network = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());
    private LocationManager manager;
    private EditText host, code;
    private TextView status, detail, position;
    private Button toggle;
    private LinearLayout credentials;
    private DrillPanel drills;
    private boolean practiceMode;
    private PhoneClient client;
    private long pendingSos;
    private final Runnable checkReply = () -> {
        if (client != null && (practiceMode || pendingSos != 0)) control("check", pendingSos, 0);
    };
    private boolean foreground, busy, asking;
    private long lastSent, lastReceived;
    private int generation;
    private final Runnable timeout = () -> {
        if (client != null) stop("No fresh location. Check GPS and pair again.", true);
    };

    int dp(int n) { return Math.round(n * getResources().getDisplayMetrics().density); }
    GradientDrawable box(int fill, int border, int radius) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(fill);
        if (border != 0) d.setStroke(dp(1), border);
        d.setCornerRadius(dp(radius));
        return d;
    }
    void add(LinearLayout parent, View v, int top) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1,-2);
        p.topMargin = dp(top);
        parent.addView(v,p);
    }
    TextView text(LinearLayout parent, String s, int size, int color, int top, boolean bold) {
        TextView v = new TextView(this);
        v.setText(s); v.setTextSize(size); v.setTextColor(color); v.setLineSpacing(dp(2),1);
        if (bold) v.setTypeface(Typeface.DEFAULT_BOLD);
        add(parent,v,top);
        return v;
    }
    Button button(LinearLayout parent, String label, int top) {
        Button button = new Button(this);
        button.setText(label);
        button.setTextSize(16);
        button.setAllCaps(false);
        button.setMinHeight(dp(49));
        button.setTextColor(Color.WHITE);
        button.setTypeface(Typeface.DEFAULT_BOLD);
        button.setBackground(box(BLUE,0,14));
        add(parent, button, top);
        return button;
    }

    int sessionNumber() { return generation; }

    private EditText field(LinearLayout parent, String label, String hint, int type) {
        TextView caption = text(parent,label,14,INK,18,true);
        EditText v = new EditText(this);
        v.setId(View.generateViewId()); caption.setLabelFor(v.getId());
        v.setSingleLine(); v.setHint(hint); v.setInputType(type); v.setTextSize(17);
        v.setTextColor(INK); v.setHintTextColor(0xff7788a1);
        v.setPadding(dp(14),dp(13),dp(14),dp(13));
        v.setBackground(box(Color.WHITE,0xffc6d4ea,12));
        v.setSaveEnabled(false); v.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);
        v.setImeOptions(android.view.inputmethod.EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING);
        add(parent,v,7);
        return v;
    }
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        manager = (LocationManager)getSystemService(LOCATION_SERVICE);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        getWindow().setStatusBarColor(BG);
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR);
        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(BG); scroll.setFitsSystemWindows(true);
        scroll.setFillViewport(true);
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(dp(18),dp(15),dp(18),dp(26));
        page.setFocusableInTouchMode(true);
        scroll.addView(page);
        TextView logo = text(page,"SafeNet",21,INK,4,true);
        android.graphics.drawable.Drawable mark = getDrawable(getApplicationInfo().icon);
        if (mark != null) {
            mark.setBounds(0,0,dp(36),dp(36));
            logo.setCompoundDrawables(mark,null,null,null); logo.setCompoundDrawablePadding(dp(10));
        }
        logo.setGravity(Gravity.CENTER_VERTICAL);
        text(page,"BIT Mesra  ·  Test only  ·  No emergency calls",14,MUTED,8,false);
        drills = new DrillPanel(this, page);
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding(dp(18),dp(17),dp(18),dp(20));
        card.setBackground(box(Color.WHITE,0xffdae4f4,20)); add(page,card,20);
        status = text(card,"Connect your laptop",18,INK,0,true);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        credentials = new LinearLayout(this);
        credentials.setOrientation(LinearLayout.VERTICAL);
        add(card, credentials, 0);
        text(credentials,"On the same Wi-Fi, open Location → Pair Android on the laptop.",14,MUTED,6,false);
        host = field(credentials,"Laptop IP address","192.168.1.10",
                InputType.TYPE_CLASS_PHONE);
        host.setKeyListener(android.text.method.DigitsKeyListener.getInstance("0123456789."));
        host.setFilters(new InputFilter[]{new InputFilter.LengthFilter(15)});
        code = field(credentials,"Pairing code","XXXX XXXX XXXX XXXX",
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS |
                InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD);
        code.setFilters(new InputFilter[]{new InputFilter.AllCaps(),new InputFilter.LengthFilter(22)});
        code.setTypeface(Typeface.MONOSPACE);
        position = text(card,"",16,INK,14,true); position.setVisibility(View.GONE);
        Button practice = button(credentials,"Pair without GPS",16);
        practice.setOnClickListener(v -> begin(true));
        detail = text(card,"Use GPS only for a live location test on campus.",14,MUTED,12,false);
        toggle = button(card,"Start sharing",10);
        style(false);
        toggle.setOnClickListener(v -> {
            if (client == null) begin(false);
            else stop("Session stopped. Pair again to restart.",false);
        });
        text(page,"Keep both screens open",15,INK,18,true);
        text(page,"Leaving this app stops the session. GPS sharing keeps one point on the laptop for up to 60 seconds. Map tiles come from OpenStreetMap.",14,MUTED,5,false);
        setContentView(scroll);
    }
    private void style(boolean active) {
        credentials.setVisibility(active ? View.GONE : View.VISIBLE);
        toggle.setText(active ? "Stop & clear" : "Start sharing GPS");
        toggle.setTextColor(active ? RED : BLUE);
        toggle.setBackground(box(Color.WHITE,active ? RED : BLUE,14));
        if (active) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    }
    boolean allowed(String p) { return checkSelfPermission(p) == PackageManager.PERMISSION_GRANTED; }
    private void begin(boolean practiceOnly) {
        if (!foreground || asking || client != null) return;
        String ip = host.getText().toString().trim();
        String secret = code.getText().toString().toUpperCase(Locale.ROOT).replaceAll("[\\s-]","");
        if (!PhoneClient.privateHost(ip)) { host.setError("Use the private IPv4 address on the dashboard"); return; }
        if (!secret.matches("[23456789ABCDEFGHJKLMNPQRSTUVWXYZ]{16}")) {
            code.setError("Enter all 16 characters shown on your laptop"); return;
        }
        if (!practiceOnly && !allowed(Manifest.permission.ACCESS_COARSE_LOCATION)) {
            asking = true;
            requestPermissions(new String[]{Manifest.permission.ACCESS_FINE_LOCATION,
                    Manifest.permission.ACCESS_COARSE_LOCATION},42);
            return;
        }
        try { client = new PhoneClient(ip, secret); }
        catch (Exception e) { detail.setText("Could not start encryption. Try again."); return; }
        ((InputMethodManager)getSystemService(Context.INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(code.getWindowToken(),0);
        status.setTextColor(TEAL); status.setText("●  Connecting");
        detail.setText("Checking your pairing code…");
        style(true); lastSent=lastReceived=0; generation++;
        practiceMode = practiceOnly;
        drills.mode(true, !practiceOnly, false);
        if (practiceOnly) control("practice", System.currentTimeMillis(), 0);
        else send(null);
    }
    @Override public void onRequestPermissionsResult(int request,String[] names,int[] results) {
        super.onRequestPermissionsResult(request,names,results);
        if (request == 43) {
            drills.setNotifications(results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED);
            return;
        }
        if (request != 42 || !asking) return;
        asking = false;
        if (allowed(Manifest.permission.ACCESS_COARSE_LOCATION)) begin(false);
        else detail.setText("Permission denied. Allow location while using the app to start.");
    }
    private void listen(boolean canTestSos) {
        boolean listening = false;
        for (String p : new String[]{LocationManager.GPS_PROVIDER,LocationManager.NETWORK_PROVIDER}) {
            if (p.equals(LocationManager.GPS_PROVIDER) && !allowed(Manifest.permission.ACCESS_FINE_LOCATION)) continue;
            try {
                if (manager.isProviderEnabled(p)) {
                    manager.requestLocationUpdates(p,3000L,0f,this,Looper.getMainLooper());
                    listening=true;
                }
            } catch (SecurityException | IllegalArgumentException ignored) { }
        }
        if (!listening) { stop("Turn on Location and allow precise GPS, then pair again.",true); return; }
        drills.mode(true, true, true);
        if (!canTestSos) drills.gpsOnly();
        status.setText("●  Connected");
        detail.setText("Waiting for a fresh location. Try an open area for better GPS.");
        main.postDelayed(timeout,120000);
    }
    @Override public void onLocationChanged(Location fix) {
        long age = SystemClock.elapsedRealtimeNanos() - fix.getElapsedRealtimeNanos();
        if (client==null || practiceMode || !foreground || busy || !fix.hasAccuracy() || fix.getAccuracy()<=0 ||
            age<0 || age>15000000000L || fix.getTime()<=lastSent ||
            (lastReceived!=0 && SystemClock.elapsedRealtime()-lastReceived<2500)) return;
        lastReceived = SystemClock.elapsedRealtime();
        lastSent = fix.getTime();
        send(fix);
    }
    @Override public void onProviderEnabled(String name) {}
    @Override public void onProviderDisabled(String name) {}
    @Override public void onStatusChanged(String name, int state, Bundle extras) {}
    private void send(Location fix) {
        final PhoneClient current = client;
        final int ticket = generation;
        busy = true;
        network.execute(() -> {
            try {
                final boolean canTestSos;
                if (fix == null) {
                    current.send("hello",0,0,0,0);
                    canTestSos = current.supportsDrills();
                } else {
                    current.send("fix",fix.getLatitude(),fix.getLongitude(),fix.getAccuracy(),fix.getTime());
                    canTestSos = false;
                }
                main.post(() -> {
                    if (ticket != generation || !foreground) return;
                    busy=false;
                    if (fix == null) { listen(canTestSos); return; }
                    status.setText("●  Sharing with laptop");
                    position.setVisibility(View.VISIBLE);
                    position.setText(String.format(Locale.US,"%.6f, %.6f",fix.getLatitude(),fix.getLongitude()));
                    detail.setText(String.format(Locale.getDefault(),"Received at %tT  ·  ±%.0f m",
                            System.currentTimeMillis(),fix.getAccuracy()));
                    main.removeCallbacks(timeout); main.postDelayed(timeout,55000);
                });
            } catch (Exception e) {
                final String help = e instanceof SecurityException ? "Pairing expired or incorrect. Use a new code." :
                    e instanceof IllegalArgumentException ? "Check automatic date and time on both devices." :
                    "Laptop unreachable. Check Wi-Fi, laptop IP and the receiver window.";
                main.post(() -> { if (ticket==generation) stop(help,true); });
            }
        });
    }
    void sendSample(int metres) {
        drills.updateOptions(false);
        control("distance", System.currentTimeMillis(), metres);
    }

    void sendSos() {
        main.removeCallbacks(checkReply);
        pendingSos = System.currentTimeMillis();
        control("sos", pendingSos, 0);
    }

    private void control(String action, long stamp, int metres) {
        final PhoneClient current = client;
        final int ticket = generation;
        if (current == null || !foreground) return;
        network.execute(() -> {
            try {
                int reply = current.control(action, stamp, metres);
                main.post(() -> {
                    if (ticket != generation || !foreground) return;
                    if (action.equals("practice")) {
                        drills.mode(true, false, true);
                        status.setText("●  Connected without GPS");
                        detail.setText("Select a distance above or try SOS. The pairing lasts up to five minutes.");
                    } else if (action.equals("distance")) {
                        drills.sample(metres);
                        return;
                    } else if (stamp != pendingSos) {
                        return; // A check started before a newer SOS.
                    } else if (pendingSos != 0) {
                        if (reply == 2) {
                            pendingSos = 0;
                            drills.acknowledged();
                        } else if (reply == 1) {
                            if (action.equals("sos")) drills.received();
                        } else {
                            stop("SOS status unavailable. Check the dashboard.", true);
                            return;
                        }
                    }
                    main.removeCallbacks(checkReply);
                    if (practiceMode || pendingSos != 0) main.postDelayed(checkReply, 2000);
                });
            } catch (Exception e) {
                String reason = e instanceof SecurityException ? "Pairing expired or unsupported. Open the updated local dashboard and pair again." :
                        e instanceof IllegalArgumentException ? "Test rejected. Check both clocks and use a new code." :
                        "Laptop unreachable. Check Wi-Fi and the receiver window.";
                main.post(() -> { if (ticket == generation) stop(reason, true); });
            }
        });
    }

    private void stop(String reason,boolean error) {
        final PhoneClient old = client;
        if (old == null) return;
        generation++; client=null; busy=false;
        main.removeCallbacks(checkReply);
        drills.mode(false, false, true);
        if (pendingSos != 0) drills.unconfirmed();
        pendingSos = 0;
        practiceMode = false;
        main.removeCallbacks(timeout);
        try { manager.removeUpdates(this); } catch (SecurityException ignored) {}
        position.setText(""); position.setVisibility(View.GONE);
        code.setText(""); style(false);
        status.setTextColor(error ? RED : MUTED);
        status.setText(error ? "●  Check connection" : "●  Sharing off");
        detail.setText(reason);
        network.execute(() -> {
            try { old.send("stop",0,0,0,0); } catch (Exception ignored) { /* Receiver expires independently. */ }
        });
    }
    @Override protected void onStart() { super.onStart(); foreground=true; drills.refreshPermission(); }
    @Override protected void onStop() {
        drills.stopSound();
        foreground=false; asking=false;
        stop("App left the screen. Pair again to restart.",false);
        super.onStop();
    }
    @Override protected void onDestroy() { network.shutdown(); super.onDestroy(); }
}
