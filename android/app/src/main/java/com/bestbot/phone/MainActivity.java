package com.bestbot.phone;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.provider.Settings;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.RadioButton;
import android.widget.RadioGroup;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;

/** One screen: status, the automatic-trading switch, demo or real money, the Capital.com details, phone settings. */
public class MainActivity extends Activity {
    private static final int BG = 0xFF0F1115, CARD = 0xFF1A1D24, TEXT = 0xFFE5E7EB, MUTED = 0xFF9CA3AF,
            GREEN = 0xFF22C55E, RED = 0xFFEF4444, BLUE = 0xFF3B82F6, FIELD = 0xFF252A33;
    private static final String PHRASE = "I UNDERSTAND THE RISK";

    private final Handler handler = new Handler(Looper.getMainLooper());
    private TextView pill, status, lastAlert, saved;
    private Switch auto;
    private RadioButton demo, real;
    private EditText key, login, password;
    private boolean updating;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().setStatusBarColor(BG);
        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(dp(18), dp(24), dp(18), dp(32));

        col.addView(text("BestBot", 30, TEXT, true));
        col.addView(text("Places BestBot's trades on your Capital.com account, by itself. Version "
                + Bridge.version(this), 14, MUTED, false));

        LinearLayout st = card(col);
        pill = text("", 15, Color.WHITE, true);
        pill.setPadding(dp(14), dp(6), dp(14), dp(6));
        st.addView(pill, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        status = text("", 14, TEXT, false);
        status.setPadding(0, dp(12), 0, 0);
        st.addView(status);
        lastAlert = text("", 13, MUTED, false);
        lastAlert.setPadding(0, dp(6), 0, 0);
        st.addView(lastAlert);

        LinearLayout sw = card(col);
        auto = new Switch(this);
        auto.setText("Automatic trading");
        auto.setTextColor(TEXT);
        auto.setTextSize(18);
        auto.setTypeface(Typeface.DEFAULT_BOLD);
        sw.addView(auto);
        sw.addView(note("Your PC trades first when it is on. Before every order the phone asks Capital.com whether that "
                + "market was already traded since the signal, so nothing is placed twice. Each trade sends you a "
                + "notification."));

        LinearLayout acc = card(col);
        acc.addView(text("Account", 17, TEXT, true));
        RadioGroup group = new RadioGroup(this);
        demo = radio("Demo account (practice money)");
        real = radio("Real money");
        group.addView(demo);
        group.addView(real);
        acc.addView(group);
        acc.addView(note("Try the demo account first: create a demo API key in Capital.com and enter it below."));

        LinearLayout cred = card(col);
        cred.addView(text("Capital.com API details", 17, TEXT, true));
        key = field("API key", false);              // visible: a mistyped or wrong paste must be seen
        login = field("Login (your Capital.com email)", false);
        password = field("API key's own password", true);
        cred.addView(key);
        cred.addView(login);
        cred.addView(password);
        Button save = button("Save", BLUE);
        cred.addView(save);
        saved = note("");
        cred.addView(saved);
        cred.addView(note("Stored encrypted with a key that never leaves this phone. Use a separate API key for the "
                + "phone if Capital.com logs the PC out."));

        LinearLayout ph = card(col);
        ph.addView(text("Keep it running", 17, TEXT, true));
        Button results = button("Results", BLUE);
        Button battery = button("Let BestBot run in the background", FIELD);
        Button notif = button("Allow notifications", FIELD);
        Button test = button("Send a test notification", FIELD);
        Button share = button("Share the order log", FIELD);
        st.addView(results);
        ph.addView(battery);
        ph.addView(notif);
        ph.addView(test);
        ph.addView(share);
        ph.addView(note("BestBot keeps the phone's processor awake while it trades, so it uses more battery: leaving "
                + "the phone on its charger is best. On Xiaomi, Huawei, Oppo, Vivo and some Samsung phones, also "
                + "allow \"Autostart\" for BestBot in the phone's settings."));

        col.addView(note("Limits: $35 per order, $65 in total, $5 or 25% of the account lost in a day, $0.50 or 5% per "
                + "US Tech 100 trade, $10 or 50% if a coin repeats its worst day, whichever is less. US Tech 100, bitcoin, "
                + "ether and XRP. Unvalidated strategy; not investment advice."));

        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(BG);
        scroll.addView(col);
        setContentView(scroll);

        save.setOnClickListener(v -> saveDetails());
        group.setOnCheckedChangeListener((g, id) -> {
            if (updating) return;
            Store.prefs(this).edit().putBoolean("live", id == real.getId()).putBoolean("auto", false).apply();
            BotService.stop(this);                   // a new account choice: switch on again on purpose
            refresh();
        });
        auto.setOnCheckedChangeListener((b, on) -> {
            if (updating) return;
            if (on) switchOn(); else switchOff();
        });
        battery.setOnClickListener(v -> askBattery());
        notif.setOnClickListener(v -> askNotifications());
        test.setOnClickListener(v -> {
            askNotifications();
            new Bridge(this, BotService.generation).alert("BestBot test", "Notifications work. Trades will appear like this.");
        });
        share.setOnClickListener(v -> shareOrderLog());
        results.setOnClickListener(v -> showResults());
        BotService.channels(this);
        askNotifications();
    }

    /** The page phone/dashboard.py draws from the order log: fills, slippage, costs and missed signals. It stays here. */
    private void showResults() {
        try {
            byte[] page = java.nio.file.Files.readAllBytes(new java.io.File(getFilesDir(), "results.html").toPath());
            android.webkit.WebView web = new android.webkit.WebView(this);
            web.loadDataWithBaseURL(null, new String(page, java.nio.charset.StandardCharsets.UTF_8), "text/html", "utf-8", null);
            android.app.Dialog d = new android.app.Dialog(this, android.R.style.Theme_DeviceDefault_NoActionBar);
            d.setContentView(web);                   // the phone's Back closes it
            d.setOnDismissListener(x -> web.destroy());
            d.show();
        } catch (java.io.IOException e) {
            Toast.makeText(this, "No results yet: switch automatic trading on and wait a minute.", Toast.LENGTH_LONG).show();
        }
    }

    /** The phone's order log (orders.jsonl, written by bot/capital_com.py) through Android's share sheet, so it can be
     *  saved to Drive or sent to yourself and analysed on the PC. It holds orders and fills, never keys or passwords. */
    private void shareOrderLog() {
        java.io.File f = new java.io.File(getFilesDir(), "orders.jsonl");
        if (!f.exists() || f.length() == 0) {
            Toast.makeText(this, "No orders yet: the log is empty.", Toast.LENGTH_LONG).show();
            return;
        }
        String text;
        // shortcut: a share text is capped near 500 KB, so only the newest 400 KB of orders go; use a file share if it grows
        try (java.io.RandomAccessFile r = new java.io.RandomAccessFile(f, "r")) {
            long from = Math.max(0, r.length() - 400_000);
            byte[] buf = new byte[(int) (r.length() - from)];
            r.seek(from);
            r.readFully(buf);
            text = new String(buf, java.nio.charset.StandardCharsets.UTF_8);
        } catch (java.io.IOException e) {
            Toast.makeText(this, "Couldn't read the order log: " + e.getMessage(), Toast.LENGTH_LONG).show();
            return;
        }
        Intent send = new Intent(Intent.ACTION_SEND);
        send.setType("text/plain");
        send.putExtra(Intent.EXTRA_SUBJECT, "BestBot orders.jsonl");
        send.putExtra(Intent.EXTRA_TEXT, text);
        startActivity(Intent.createChooser(send, "Share the order log"));
    }

    @Override
    protected void onResume() {
        super.onResume();
        refresh();
        handler.postDelayed(ticker, 3000);
    }

    @Override
    protected void onPause() {
        handler.removeCallbacks(ticker);
        super.onPause();
    }

    private final Runnable ticker = new Runnable() {
        @Override
        public void run() {
            refresh();
            handler.postDelayed(this, 3000);
        }
    };

    private void refresh() {
        updating = true;
        SharedPreferences p = Store.prefs(this);
        boolean on = Store.auto(this), live = Store.live(this);
        auto.setChecked(on);
        (live ? real : demo).setChecked(true);
        pill.setText(on ? (live ? "ON · REAL MONEY" : "ON · DEMO") : "OFF");
        pill.setBackground(round(on ? (live ? RED : GREEN) : FIELD, 40));
        status.setText(on ? p.getString("status", "Starting…") : "Automatic trading is off. Nothing is traded from this phone.");
        lastAlert.setText("Last notification: " + p.getString("last_alert", "none yet"));
        saved.setText(Store.hasCredentials(this) ? "Details saved ✓ key: " + p.getString("key_hint", "save again to see")
                + " (type new ones to replace them)" : "No details saved yet.");
        updating = false;
    }

    private void saveDetails() {
        String k = key.getText().toString().trim(), l = login.getText().toString().trim(),
                pw = password.getText().toString();
        if (k.isEmpty() || l.isEmpty() || pw.isEmpty()) {
            toast("Fill in all three fields.");
            return;
        }
        try {
            Store.putSecret(this, Store.KEY, k);
            Store.putSecret(this, Store.LOGIN, l);
            Store.putSecret(this, Store.PASSWORD, pw);
            // lengths and check codes, never the characters: enough to compare with what logs in elsewhere
            Store.prefs(this).edit().putString("key_hint", k.length() + " characters"
                    + (k.matches("(?s).*\\s.*") ? ", with a space inside: not a key" : "")
                    + ", check " + check(k) + " · email check " + check(l) + " · password check " + check(pw.trim())).apply();
        } catch (Exception e) {
            toast("Couldn't save: " + e.getMessage());
            return;
        }
        key.setText("");
        password.setText("");
        login.setText("");
        toast("Saved.");
        if (Store.auto(this)) {                      // new details: restart with them
            BotService.stop(this);
            BotService.start(this);
        }
        refresh();
    }

    /** The first 4 hex characters of its SHA-256: equal codes mean identical text, and they reveal nothing usable. */
    static String check(String s) throws Exception {
        byte[] h = java.security.MessageDigest.getInstance("SHA-256").digest(s.getBytes(java.nio.charset.StandardCharsets.UTF_8));
        return String.format("%02X%02X", h[0], h[1]);
    }

    private void switchOn() {
        if (!Store.hasCredentials(this)) {
            toast("Save your Capital.com API details first.");
            refresh();
            return;
        }
        if (!Store.live(this)) {
            enable();
            return;
        }
        EditText typed = field(PHRASE, false);
        new AlertDialog.Builder(this)
                .setTitle("Real money, without asking you")
                .setMessage("BestBot will place real-money trades on its own, within your limits, and notify you after "
                        + "each one. Type " + PHRASE + " to switch it on.")
                .setView(typed)
                .setPositiveButton("Switch on", (d, w) -> {
                    if (PHRASE.equals(typed.getText().toString().trim())) enable();
                    else toast("Not switched on: the words didn't match.");
                    refresh();
                })
                .setNegativeButton("Cancel", (d, w) -> refresh())
                .setOnCancelListener(d -> refresh())
                .show();
    }

    private void enable() {
        Store.prefs(this).edit().putBoolean("auto", true).putString("status", "Starting…").apply();
        BotService.start(this);
        askBattery();
        refresh();
    }

    private void switchOff() {
        Store.prefs(this).edit().putBoolean("auto", false).apply();
        BotService.stop(this);
        refresh();
    }

    private void askBattery() {
        PowerManager pm = getSystemService(PowerManager.class);
        if (pm.isIgnoringBatteryOptimizations(getPackageName())) {
            toast("BestBot may already run in the background.");
            return;
        }
        startActivity(new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:" + getPackageName())));
    }

    private void askNotifications() {
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 1);
        }
    }

    // -- looks
    private LinearLayout card(LinearLayout parent) {
        LinearLayout c = new LinearLayout(this);
        c.setOrientation(LinearLayout.VERTICAL);
        c.setPadding(dp(16), dp(16), dp(16), dp(16));
        c.setBackground(round(CARD, 16));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(16);
        parent.addView(c, lp);
        return c;
    }

    private TextView text(String s, int sp, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTextColor(color);
        if (bold) t.setTypeface(Typeface.DEFAULT_BOLD);
        return t;
    }

    private TextView note(String s) {
        TextView t = text(s, 13, MUTED, false);
        t.setPadding(0, dp(8), 0, 0);
        t.setLineSpacing(0, 1.15f);
        return t;
    }

    private RadioButton radio(String s) {
        RadioButton r = new RadioButton(this);
        r.setId(View.generateViewId());
        r.setText(s);
        r.setTextColor(TEXT);
        r.setTextSize(15);
        return r;
    }

    private EditText field(String hint, boolean secret) {
        EditText e = new EditText(this);
        e.setHint(hint);
        e.setHintTextColor(MUTED);
        e.setTextColor(TEXT);
        e.setSingleLine(true);
        e.setBackground(round(FIELD, 10));
        e.setPadding(dp(12), dp(12), dp(12), dp(12));
        e.setInputType(secret ? InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD
                : InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(10);
        e.setLayoutParams(lp);
        return e;
    }

    private Button button(String s, int color) {
        Button b = new Button(this);
        b.setText(s);
        b.setAllCaps(false);
        b.setTextColor(Color.WHITE);
        b.setTextSize(15);
        b.setBackground(round(color, 12));
        b.setGravity(Gravity.CENTER);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(48));
        lp.topMargin = dp(12);
        b.setLayoutParams(lp);
        return b;
    }

    private GradientDrawable round(int color, int radiusDp) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(color);
        d.setCornerRadius(dp(radiusDp));
        return d;
    }

    private int dp(int v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    private void toast(String s) { Toast.makeText(this, s, Toast.LENGTH_LONG).show(); }
}
