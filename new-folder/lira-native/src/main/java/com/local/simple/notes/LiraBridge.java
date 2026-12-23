package com.local.simple.notes;

import android.app.AlarmManager;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.util.Log;
import android.webkit.JavascriptInterface;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** window.LiraN in the page: Lira's keyboard, and habit reminders sent in one go. Nothing here blocks the page. */
public class LiraBridge {
    static final ExecutorService IO = Executors.newSingleThreadExecutor(new java.util.concurrent.ThreadFactory() {
        @Override public Thread newThread(Runnable r) {
            Thread t = new Thread(r, "lira-io");
            t.setPriority(Thread.NORM_PRIORITY - 1);
            return t;
        }
    });

    private final Context app;
    private final LiraShell shell;

    LiraBridge(Context c, LiraShell shell) {
        app = c.getApplicationContext();
        this.shell = shell;
    }

    /** {"op":"show",...} / {"op":"hide","ime":bool} / {"op":"caps","v":bool} — see LiraShell.command. */
    @JavascriptInterface
    public boolean kb(String json) {
        try {
            final JSONObject o = new JSONObject(json);
            shell.post(new Runnable() { @Override public void run() { shell.command(o); } });
            return true;
        } catch (Throwable t) {
            Log.w(ScreenTime.TAG, "kb", t);
            return false;
        }
    }

    /** The same "schedule?id=…&title=…&at=…" / "cancel?id=…" commands the page used to send one by one. */
    @JavascriptInterface
    public boolean alarms(String json) {
        try {
            final JSONArray list = new JSONArray(json);
            IO.execute(new Runnable() {
                @Override public void run() {
                    boolean channel = false;
                    for (int i = 0; i < list.length(); i++) {
                        try {
                            Uri u = Uri.parse("lirahabit://" + list.getString(i));
                            if ("schedule".equals(u.getHost()) && !channel) { channel(app); channel = true; }
                            alarm(app, u);
                        } catch (Throwable t) {
                            Log.w(ScreenTime.TAG, "alarm", t);
                        }
                    }
                }
            });
            return true;
        } catch (Throwable t) {
            Log.w(ScreenTime.TAG, "alarms", t);
            return false;
        }
    }

    /** Same pending intents as MainActivity.handleAlarm, so reminders set by older versions are replaced. */
    static void alarm(Context c, Uri u) {
        String id = u.getQueryParameter("id"), title = u.getQueryParameter("title"), at = u.getQueryParameter("at");
        if (id == null) return;
        Intent i = new Intent(id).setClassName(c, "com.local.simple.notes.HabitReceiver");
        if (title != null) i.putExtra("title", title);
        PendingIntent p = PendingIntent.getBroadcast(c, id.hashCode(), i, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        AlarmManager am = (AlarmManager) c.getSystemService(Context.ALARM_SERVICE);
        if ("cancel".equals(u.getHost())) am.cancel(p);
        else if ("schedule".equals(u.getHost()) && at != null) {
            am.setInexactRepeating(AlarmManager.RTC_WAKEUP, Long.parseLong(at), 7L * AlarmManager.INTERVAL_DAY, p);
        }
    }

    static void channel(Context c) {
        if (Build.VERSION.SDK_INT < 26) return;
        NotificationManager nm = (NotificationManager) c.getSystemService(Context.NOTIFICATION_SERVICE);
        nm.createNotificationChannel(new NotificationChannel("lira_habits", "Привычки", NotificationManager.IMPORTANCE_DEFAULT));
    }
}
