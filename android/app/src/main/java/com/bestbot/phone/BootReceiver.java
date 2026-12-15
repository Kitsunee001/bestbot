package com.bestbot.phone;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** Starts BestBot when the phone starts (and after an app update), if automatic trading is on. */
public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        String a = intent.getAction();
        if ((Intent.ACTION_BOOT_COMPLETED.equals(a) || Intent.ACTION_MY_PACKAGE_REPLACED.equals(a)) && Store.auto(context)) {
            BotService.start(context);
        }
    }
}
