package com.local.simple.notes;

import static org.junit.Assert.*;
import static org.robolectric.Shadows.shadowOf;

import android.app.Activity;
import android.app.AlarmManager;
import android.app.Application;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.os.SystemClock;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.webkit.ValueCallback;

import org.json.JSONObject;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import org.robolectric.shadows.ShadowLooper;

import java.io.File;
import java.io.FileOutputStream;
import java.util.ArrayList;
import java.util.concurrent.TimeUnit;

@RunWith(RobolectricTestRunner.class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = 31, qualifiers = "w393dp-h852dp-xxhdpi")
public class LiraKeyboardTest {
    static final File OUT = new File(System.getProperty("render.dir", "target/render"));
    final ArrayList<String> calls = new ArrayList<String>();
    String answer = "false";
    boolean toSystem, closed;
    LiraKeyboard k;
    float d;
    long down;

    @Before public void setUp() {
        Activity a = Robolectric.buildActivity(Activity.class).setup().get();
        d = a.getResources().getDisplayMetrics().density;
        k = new LiraKeyboard(a, new LiraKeyboard.Host() {
            @Override public void js(String code, ValueCallback<String> done) {
                calls.add(code.replace("window.__lk?__lk.", "").replace(":null", ""));
                done.onReceiveValue(answer);
            }
            @Override public void toSystem() { toSystem = true; }
            @Override public void close() { closed = true; }
        });
        android.widget.FrameLayout f = new android.widget.FrameLayout(a);
        f.addView(k);
        a.setContentView(f);
        k.setRoom(Math.round(393 * d), Math.round(800 * d));
        k.measure(View.MeasureSpec.makeMeasureSpec(Math.round(393 * d), View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(k.viewHeight(), View.MeasureSpec.EXACTLY));
        k.layout(0, 0, Math.round(393 * d), k.viewHeight());
        k.setField(false, ",", "nl", false);
        k.reset();
    }

    LiraKeyboard.Key key(int code, String text) {
        for (LiraKeyboard.Key q : k.keysForTest()) if (q.code == code && (text == null || q.text.equals(text))) return q;
        throw new AssertionError("no key " + code + " " + text);
    }
    LiraKeyboard.Key ch(String s) { return key(LiraKeyboard.CHAR, s); }

    void ev(int action, float x, float y) {
        if (action == MotionEvent.ACTION_DOWN) down = SystemClock.uptimeMillis();
        MotionEvent e = MotionEvent.obtain(down, SystemClock.uptimeMillis(), action, x, y, 0);
        k.onTouchEvent(e);
        e.recycle();
    }
    void tap(LiraKeyboard.Key q) { ev(MotionEvent.ACTION_DOWN, q.hit.centerX(), q.hit.centerY()); ev(MotionEvent.ACTION_UP, q.hit.centerX(), q.hit.centerY()); }
    void idle(long ms) { ShadowLooper.idleMainLooper(ms, TimeUnit.MILLISECONDS); }
    String said() { String s = String.join(" ", calls); calls.clear(); return s; }

    @Test public void lettersShiftAndLanguage() {
        tap(ch("п")); assertEquals("t(\"п\")", said());
        tap(key(LiraKeyboard.SHIFT, null)); tap(ch("п")); tap(ch("р")); assertEquals("t(\"П\") t(\"р\")", said());
        idle(1000);
        tap(key(LiraKeyboard.SHIFT, null)); idle(100); tap(key(LiraKeyboard.SHIFT, null));
        assertEquals(LiraKeyboard.SHIFT_LOCK, k.shiftForTest());
        tap(ch("п")); tap(ch("р")); assertEquals("t(\"П\") t(\"Р\")", said());
        tap(key(LiraKeyboard.SHIFT, null)); assertEquals(LiraKeyboard.SHIFT_OFF, k.shiftForTest());
        // the page says when a sentence starts
        answer = "true"; tap(key(LiraKeyboard.SPACE, null)); answer = "false"; tap(ch("д")); tap(ch("а"));
        assertEquals("t(' ') t(\"Д\") t(\"а\")", said());
        tap(key(LiraKeyboard.LANG, null)); tap(ch("q")); tap(key(LiraKeyboard.LANG, null)); tap(ch("ф")); assertEquals("t(\"q\") t(\"ф\")", said());
        for (String s : "йцукенгшщзхфывапролджэячсмитьбю1234567890".split("")) ch(s);
    }

    @Test public void longPressGivesYoAndHardSign() {
        LiraKeyboard.Key e = ch("е");
        ev(MotionEvent.ACTION_DOWN, e.hit.centerX(), e.hit.centerY()); idle(400); ev(MotionEvent.ACTION_UP, e.hit.centerX(), e.hit.centerY());
        assertEquals("t(\"ё\")", said());
        LiraKeyboard.Key b = ch("ь");
        ev(MotionEvent.ACTION_DOWN, b.hit.centerX(), b.hit.centerY()); idle(400); ev(MotionEvent.ACTION_UP, b.hit.centerX(), b.hit.centerY());
        assertEquals("t(\"ъ\")", said());
        // sliding picks another sign
        LiraKeyboard.Key p = ch(".");
        ev(MotionEvent.ACTION_DOWN, p.hit.centerX(), p.hit.centerY()); idle(400);
        ev(MotionEvent.ACTION_MOVE, 393 * d - 4 * d, p.hit.centerY()); ev(MotionEvent.ACTION_UP, 393 * d - 4 * d, p.hit.centerY());
        assertEquals("t(\"…\")", said());
    }

    @Test public void twoThumbsKeepOrder() {
        LiraKeyboard.Key a = ch("а"), o = ch("о");
        long t0 = SystemClock.uptimeMillis();
        MotionEvent.PointerProperties[] pp = {new MotionEvent.PointerProperties(), new MotionEvent.PointerProperties()};
        MotionEvent.PointerCoords[] pc = {new MotionEvent.PointerCoords(), new MotionEvent.PointerCoords()};
        pp[0].id = 0; pp[1].id = 1;
        pc[0].x = a.hit.centerX(); pc[0].y = a.hit.centerY(); pc[1].x = o.hit.centerX(); pc[1].y = o.hit.centerY();
        k.onTouchEvent(MotionEvent.obtain(t0, t0, MotionEvent.ACTION_DOWN, 1, pp, pc, 0, 0, 1, 1, 0, 0, 0, 0));
        k.onTouchEvent(MotionEvent.obtain(t0, t0, MotionEvent.ACTION_POINTER_DOWN | (1 << MotionEvent.ACTION_POINTER_INDEX_SHIFT), 2, pp, pc, 0, 0, 1, 1, 0, 0, 0, 0));
        assertEquals("t(\"а\")", said());
        k.onTouchEvent(MotionEvent.obtain(t0, t0, MotionEvent.ACTION_POINTER_UP, 2, pp, pc, 0, 0, 1, 1, 0, 0, 0, 0));
        MotionEvent.PointerProperties[] p1 = {pp[1]}; MotionEvent.PointerCoords[] c1 = {pc[1]};
        k.onTouchEvent(MotionEvent.obtain(t0, t0, MotionEvent.ACTION_UP, 1, p1, c1, 0, 0, 1, 1, 0, 0, 0, 0));
        assertEquals("t(\"о\")", said());
    }

    @Test public void backspaceRepeatsAndSwipes() {
        LiraKeyboard.Key q = key(LiraKeyboard.DEL, null);
        tap(q); assertEquals("del()", said());
        ev(MotionEvent.ACTION_DOWN, q.hit.centerX(), q.hit.centerY()); idle(380 + 48 * 4 + 5); ev(MotionEvent.ACTION_UP, q.hit.centerX(), q.hit.centerY());
        int n = calls.size(); assertTrue("repeats " + n, n >= 5 && n <= 7); calls.clear(); idle(1000); assertEquals("", said());
        ev(MotionEvent.ACTION_DOWN, q.hit.centerX(), q.hit.centerY());
        ev(MotionEvent.ACTION_MOVE, q.hit.centerX() - 60 * d, q.hit.centerY());
        ev(MotionEvent.ACTION_UP, q.hit.centerX() - 60 * d, q.hit.centerY());
        assertEquals("del() selw(2) dels()", said());
    }

    @Test public void spaceSwipeMovesTheCaret() {
        LiraKeyboard.Key s = key(LiraKeyboard.SPACE, null);
        float x = s.hit.centerX(), y = s.hit.centerY();
        ev(MotionEvent.ACTION_DOWN, x, y); ev(MotionEvent.ACTION_MOVE, x - 20 * d, y); ev(MotionEvent.ACTION_MOVE, x - 47 * d, y); ev(MotionEvent.ACTION_UP, x - 47 * d, y);
        assertEquals("cur(-3)", said());
    }

    @Test public void pagesNumbersAndButtons() {
        tap(key(LiraKeyboard.SYM, null)); tap(ch("₼")); tap(key(LiraKeyboard.SYM2, null)); tap(ch("€")); tap(key(LiraKeyboard.ABC, null)); assertEquals("t(\"₼\") t(\"€\")", said());
        k.setField(true, ",", "next", false); tap(ch("7")); tap(ch(",")); tap(ch("5")); tap(key(LiraKeyboard.ENTER, null)); assertEquals("t(\"7\") t(\",\") t(\"5\") enter()", said());
        k.setField(false, ",", "nl", true); tap(ch("п")); assertEquals("t(\"П\")", said());
        tap(key(LiraKeyboard.SYSTEM, null)); assertTrue(toSystem); tap(key(LiraKeyboard.HIDE, null)); assertTrue(closed);
        assertFalse("the clear strip on top belongs to the page", k.onTouchEvent(MotionEvent.obtain(0, 0, MotionEvent.ACTION_DOWN, 100, 10, 0)));
        // every point of the keyboard belongs to some key
        for (float y = k.popForTest() + 37 * d; y < k.viewHeight(); y += 7 * d) for (float x = 1; x < 393 * d; x += 9 * d) assertNotNull(k.at(x, y));
    }

    @Test public void globeComesBeforeTheComma() {
        for (int page = 0; page < 3; page++) {
            float sym = key(page == 0 ? LiraKeyboard.SYM : LiraKeyboard.ABC, null).hit.centerX(), globe = key(LiraKeyboard.LANG, null).hit.centerX();
            float comma = ch(",").hit.centerX(), space = key(LiraKeyboard.SPACE, null).hit.centerX();
            assertTrue("page " + page, sym < globe && globe < comma && comma < space);
            if (page < 2) tap(key(page == 0 ? LiraKeyboard.SYM : LiraKeyboard.SYM2, null));
        }
        tap(key(LiraKeyboard.ABC, null)); said();
        tap(ch(",")); assertEquals("t(\",\")", said());
        LiraKeyboard.Key c = ch(",");
        ev(MotionEvent.ACTION_DOWN, c.hit.centerX(), c.hit.centerY()); idle(400); ev(MotionEvent.ACTION_UP, c.hit.centerX(), c.hit.centerY());
        assertEquals("t(\";\")", said());
        tap(key(LiraKeyboard.LANG, null)); tap(ch("q")); assertEquals("t(\"q\")", said());
    }

    @Test public void remembersOnlyTheLanguage() throws Exception {
        tap(ch("п")); tap(key(LiraKeyboard.LANG, null));
        Application app = RuntimeEnvironment.getApplication();
        assertEquals("{lang=en}", app.getSharedPreferences("lira_keyboard", 0).getAll().toString());
    }

    @Test public void shellSwitchesAndBackCloses() throws Exception {
        Activity a = Robolectric.buildActivity(Activity.class).setup().get();
        LiraWebView w = new LiraWebView(a);
        LiraShell.prepare(a, w); LiraShell.show(a, w);
        LiraShell s = (LiraShell) w.getParent();
        assertSame(s, ((android.view.ViewGroup) a.findViewById(android.R.id.content)).getChildAt(0));
        assertEquals("vh would be 0 on the page", android.view.ViewGroup.LayoutParams.MATCH_PARENT, w.getLayoutParams().height);
        assertEquals(android.view.ViewGroup.LayoutParams.MATCH_PARENT, w.getLayoutParams().width);
        idle(50);
        int full = s.pageHeight; assertTrue(full > 0); // Robolectric gives a WebView no size of its own
        s.command(new JSONObject("{\"op\":\"show\",\"mode\":\"text\",\"enter\":\"nl\",\"caps\":true}")); idle(300);
        assertTrue(s.keysOn()); assertTrue(w.ownKeys); assertNull(w.onCreateInputConnection(new android.view.inputmethod.EditorInfo()));
        assertEquals(full - s.keys.keysHeight(), s.pageHeight); assertEquals(View.VISIBLE, s.keys.getVisibility());
        // coming back to the app must not bring the system keyboard up over Lira's
        assertFalse(w.onCheckIsTextEditor());
        int resize = android.view.WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE;
        assertEquals(resize | android.view.WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN, a.getWindow().getAttributes().softInputMode);
        s.onWindowFocusChanged(false); s.onWindowFocusChanged(true); idle(2500); assertTrue(s.keysOn());
        assertEquals(s.pageHeight, s.keys.getBottom() - s.keys.keysHeight());
        assertTrue(s.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_BACK))); assertTrue(s.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_UP, KeyEvent.KEYCODE_BACK)));
        assertEquals("the system keyboard is the default again", resize, a.getWindow().getAttributes().softInputMode);
        idle(400); assertFalse(s.keysOn()); assertEquals(full, s.pageHeight); assertEquals(View.GONE, s.keys.getVisibility()); assertFalse(a.isFinishing());
        // handing over: the keyboard waits for the system one, but never for ever
        s.command(new JSONObject("{\"op\":\"show\"}")); idle(300); s.command(new JSONObject("{\"op\":\"hide\",\"ime\":true}")); idle(100);
        assertEquals(View.VISIBLE, s.keys.getVisibility()); assertFalse(w.ownKeys); idle(1200); assertEquals(View.GONE, s.keys.getVisibility()); assertEquals(full, s.pageHeight);
        // the system keyboard took part of the window: only the rest is added, so the page does not jump
        s.command(new JSONObject("{\"op\":\"show\"}")); idle(300);
        int ime = Math.round(280 * d); s.measure(View.MeasureSpec.makeMeasureSpec(s.getWidth(), View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(full - ime, View.MeasureSpec.EXACTLY));
        s.layout(0, 0, s.getWidth(), full - ime); assertEquals(full - Math.max(ime, s.keys.keysHeight()), s.pageHeight);
    }

    @Test public void remindersMatchTheOldOnes() throws Exception {
        Application app = RuntimeEnvironment.getApplication();
        LiraBridge b = new LiraBridge(app, null);
        long at = System.currentTimeMillis() + 3600_000L;
        assertTrue(b.alarms("[\"cancel?id=h1%3A1\",\"schedule?id=h1%3A1&title=%D0%92%D0%BE%D0%B4%D0%B0&at=" + at + "\",\"schedule?id=h1%3A3&title=x&at=" + at + "\",\"cancel?id=h1%3A3\"]"));
        LiraBridge.IO.submit(new Runnable() { @Override public void run() {} }).get();
        org.robolectric.shadows.ShadowAlarmManager am = shadowOf((AlarmManager) app.getSystemService(Context.ALARM_SERVICE));
        assertEquals(1, am.getScheduledAlarms().size());
        assertEquals(at, am.peekNextScheduledAlarm().getTriggerAtMs()); assertEquals(604800000L, am.peekNextScheduledAlarm().getIntervalMs());
        org.robolectric.shadows.ShadowPendingIntent p = shadowOf(am.peekNextScheduledAlarm().operation);
        Intent i = p.getSavedIntent();
        assertEquals("h1:1", i.getAction()); assertEquals("Вода", i.getStringExtra("title")); assertEquals("com.local.simple.notes.HabitReceiver", i.getComponent().getClassName());
        assertEquals("h1:1".hashCode(), p.getRequestCode()); assertEquals(0xc000000, p.getFlags());
        assertFalse(b.alarms("broken"));
    }

    @Test public void renders() throws Exception {
        OUT.mkdirs();
        shot("kb_ru"); LiraKeyboard.Key e = ch("е"); ev(MotionEvent.ACTION_DOWN, e.hit.centerX(), e.hit.centerY()); shot("kb_press"); idle(400); shot("kb_alt"); ev(MotionEvent.ACTION_UP, e.hit.centerX(), e.hit.centerY());
        tap(key(LiraKeyboard.SHIFT, null)); tap(key(LiraKeyboard.LANG, null)); shot("kb_en"); tap(key(LiraKeyboard.SYM, null)); shot("kb_sym"); tap(key(LiraKeyboard.SYM2, null)); shot("kb_sym2");
        k.setField(true, ",", "next", false); shot("kb_num");
    }

    void shot(String n) throws Exception {
        Bitmap b = Bitmap.createBitmap(k.getWidth(), k.getHeight(), Bitmap.Config.ARGB_8888);
        Canvas c = new Canvas(b); c.drawColor(0xff0b0b0e); k.draw(c);
        FileOutputStream o = new FileOutputStream(new File(OUT, n + ".png")); b.compress(Bitmap.CompressFormat.PNG, 100, o); o.close();
    }
}
