package com.bestbot.phone;

import android.app.Notification;
import android.app.NotificationManager;
import android.content.Context;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicInteger;

/** What phone/follower.py calls back: a notification per trade, the status line, and whether to stop. */
public final class Bridge {
    private static final AtomicInteger NEXT_ID = new AtomicInteger(100);
    private final Context context;

    Bridge(Context context) { this.context = context.getApplicationContext(); }

    public void alert(String title, String text) {
        Notification n = new Notification.Builder(context, BotService.TRADES)
                .setSmallIcon(R.drawable.ic_bestbot)
                .setContentTitle(title)
                .setContentText(text)
                .setStyle(new Notification.BigTextStyle().bigText(text))
                .setAutoCancel(true)
                .build();
        context.getSystemService(NotificationManager.class).notify(NEXT_ID.incrementAndGet(), n);
        String when = new SimpleDateFormat("dd MMM HH:mm", Locale.US).format(new Date());
        Store.prefs(context).edit().putString("last_alert", when + " · " + title).apply();
    }

    public void status(String text) {
        Store.prefs(context).edit().putString("status", text).apply();
    }

    public boolean stopped() { return BotService.stopRequested; }
}
