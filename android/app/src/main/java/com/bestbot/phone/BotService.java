package com.bestbot.phone;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;

import com.chaquo.python.Python;

/**
 * Runs phone/follower.py for as long as automatic trading is on: started by the app's switch and at every phone
 * start (BootReceiver), restarted by Android if it is killed (START_STICKY), with the processor kept awake so the
 * market checks happen on time.
 */
public class BotService extends Service {
    static final String RUNNING = "running", TRADES = "trades";
    // Every stop bumps it: the running follower ends at its next look and a new one waits for that, so new details
    // are used at once and two followers never run together (a quick stop + start used to leave the old one running).
    static volatile int generation;
    private static Thread worker;
    private static int workerGeneration = -1;

    static void start(Context c) {
        c.startForegroundService(new Intent(c, BotService.class));
    }

    static void stop(Context c) {
        generation++;
        c.stopService(new Intent(c, BotService.class));
    }

    static void channels(Context c) {
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(RUNNING, "BestBot running", NotificationManager.IMPORTANCE_LOW));
        nm.createNotificationChannel(new NotificationChannel(TRADES, "Trades and problems", NotificationManager.IMPORTANCE_HIGH));
    }

    @Override
    public void onCreate() {
        super.onCreate();
        channels(this);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class),
                PendingIntent.FLAG_IMMUTABLE);
        Notification n = new Notification.Builder(this, RUNNING)
                .setSmallIcon(R.drawable.ic_bestbot)
                .setContentTitle("BestBot is trading automatically")
                .setContentText(Store.live(this) ? "Real-money account" : "Demo account")
                .setContentIntent(open)
                .setOngoing(true)
                .build();
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        } else {
            startForeground(1, n);
        }
        if (!Store.auto(this)) {                     // switched off meanwhile: nothing to run
            stopSelf();
            return START_NOT_STICKY;
        }
        if (worker == null || !worker.isAlive() || workerGeneration != generation) {
            Thread old = worker;
            int g = workerGeneration = generation;
            worker = new Thread(() -> loop(old, g), "bestbot-follower");
            worker.start();
        }
        return START_STICKY;
    }

    private void loop(Thread old, int g) {
        try {
            if (old != null) old.join();             // the previous follower finishes its look first
        } catch (InterruptedException e) {
            return;
        }
        PowerManager.WakeLock wake = getSystemService(PowerManager.class)
                .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "bestbot:follower");
        wake.acquire();
        Bridge bridge = new Bridge(this, g);
        try {
            while (!bridge.stopped()) {
                try {
                    String key = Store.getSecret(this, Store.KEY), login = Store.getSecret(this, Store.LOGIN),
                            pwd = Store.getSecret(this, Store.PASSWORD);
                    Python.getInstance().getModule("follower").callAttr("start", bridge,
                            getFilesDir().getAbsolutePath(), key, login, pwd, Store.live(this));
                } catch (Throwable t) {                // e.g. no credentials yet, or Capital.com refused the login
                    bridge.status("Stopped by an error, retrying in a minute: " + t.getMessage());
                }
                for (int i = 0; i < 60 && !bridge.stopped(); i++) {
                    try { Thread.sleep(1000); } catch (InterruptedException e) { return; }
                }
            }
        } finally {
            if (wake.isHeld()) wake.release();
        }
    }

    @Override
    public void onDestroy() {
        generation++;
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) { return null; }
}
