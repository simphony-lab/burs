package com.local.simple.notes;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.app.Activity;
import android.content.Context;
import android.content.res.Configuration;
import android.os.Build;
import android.util.Log;
import android.view.Display;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.view.animation.DecelerateInterpolator;
import android.view.inputmethod.InputMethodManager;

import org.json.JSONObject;

/**
 * Holds the page and, under it, Lira's own keyboard. The system keyboard stays the default; the page asks
 * for Lira's one ("show") when its small button is pressed. The two take the same place on screen, so
 * switching does not make the page jump.
 */
public class LiraShell extends ViewGroup {
    static final int IME_WAIT_MS = 700;

    final Activity activity;
    final LiraWebView web;
    final LiraKeyboard keys;
    /** Lira's keyboard is on. */
    private boolean on;
    /** Lira's keyboard stays on screen until the system one has come up in its place. */
    private boolean handover;
    private int fullHeight, lastWidth, ime;
    int pageHeight;
    private boolean imeShown;
    private int navColor;
    private boolean navSaved;

    private LiraShell(Activity a, LiraWebView w) {
        super(a);
        activity = a;
        web = w;
        keys = new LiraKeyboard(a, new LiraKeyboard.Host() {
            @Override public void js(String code, android.webkit.ValueCallback<String> done) {
                web.evaluateJavascript(code, done);
            }

            @Override public void toSystem() { js("window.__lk&&__lk.system()", null); }

            @Override public void close() { closeKeys(); }
        });
        // MATCH_PARENT matters: with WRAP_CONTENT a WebView makes every vh on the page 0 and the sheets collapse
        addView(web, new LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT));
        addView(keys);
        keys.setVisibility(GONE);
    }

    /** Before the page loads: puts the page into the shell and gives it window.LiraN. */
    static void prepare(Activity a, android.webkit.WebView w) {
        try {
            LiraShell s = new LiraShell(a, (LiraWebView) w);
            w.addJavascriptInterface(new LiraBridge(a, s), "LiraN");
        } catch (Throwable t) {
            Log.w(ScreenTime.TAG, "shell", t);
        }
    }

    /** Called by MainActivity instead of setContentView(webView). Never leaves the app without its page. */
    public static void show(Activity a, android.webkit.WebView w) {
        try {
            a.getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
            a.setContentView(w.getParent() instanceof LiraShell ? (View) w.getParent() : w);
        } catch (Throwable t) {
            Log.w(ScreenTime.TAG, "shell", t);
            if (w.getParent() instanceof ViewGroup) ((ViewGroup) w.getParent()).removeView(w);
            a.setContentView(w);
        }
        try {
            fastDisplay(a);
        } catch (Throwable t) {
            Log.w(ScreenTime.TAG, "display", t);
        }
    }

    /** Asks for the display's fastest mode at the current resolution (90/120/144 Hz where the phone has it). */
    static void fastDisplay(Activity a) {
        Display d = a.getWindowManager().getDefaultDisplay();
        Display.Mode now = d.getMode(), best = now;
        for (Display.Mode m : d.getSupportedModes()) {
            if (m.getPhysicalWidth() == now.getPhysicalWidth() && m.getPhysicalHeight() == now.getPhysicalHeight()
                    && m.getRefreshRate() > best.getRefreshRate() + .5f) best = m;
        }
        if (best.getRefreshRate() < 61f) return;
        WindowManager.LayoutParams p = a.getWindow().getAttributes();
        p.preferredDisplayModeId = best.getModeId();
        a.getWindow().setAttributes(p);
    }

    // ------------------------------------------------------------------ commands from the page

    void command(JSONObject o) {
        String op = o.optString("op");
        if ("caps".equals(op)) keys.setAutoCaps(o.optBoolean("v"));
        else if ("show".equals(op)) {
            keys.setField("num".equals(o.optString("mode")), o.optString("dot", ","), o.optString("enter", "nl"), o.optBoolean("caps"));
            showKeys();
        } else if ("hide".equals(op)) hideKeys(o.optBoolean("ime"));
    }

    boolean keysOn() { return on; }

    private InputMethodManager imm() {
        return (InputMethodManager) getContext().getSystemService(Context.INPUT_METHOD_SERVICE);
    }

    private void showKeys() {
        handover = false;
        if (on) return;
        on = true;
        web.ownKeys = true;
        keepSystemKeyboardAway(true);
        InputMethodManager m = imm();
        m.restartInput(web);
        m.hideSoftInputFromWindow(web.getWindowToken(), 0);
        keys.animate().cancel();
        keys.setVisibility(VISIBLE);
        keys.reset();
        bars(true);
        if (ime == 0) {
            keys.setTranslationY(keys.keysHeight());
            keys.animate().translationY(0).setDuration(190).setInterpolator(new DecelerateInterpolator(2f)).setListener(null).start();
        } else keys.setTranslationY(0);
        requestLayout();
    }

    private void hideKeys(boolean toIme) {
        if (!on) return;
        on = false;
        web.ownKeys = false;
        keepSystemKeyboardAway(false);
        keys.cancelTouches();
        InputMethodManager m = imm();
        m.restartInput(web);
        if (toIme) {
            handover = true;
            m.showSoftInput(web, 0);
            postDelayed(new Runnable() { @Override public void run() { if (handover) finishHide(true); } }, IME_WAIT_MS);
        } else finishHide(true);
    }

    /** Coming back to the app, Android brings the system keyboard up again by itself, on top of Lira's. */
    private void keepSystemKeyboardAway(boolean away) {
        activity.getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE
                | (away ? WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN : WindowManager.LayoutParams.SOFT_INPUT_STATE_UNSPECIFIED));
    }

    private final Runnable sendAway = new Runnable() {
        @Override public void run() {
            if (on && imeUp()) imm().hideSoftInputFromWindow(web.getWindowToken(), 0);
        }
    };

    @Override public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        removeCallbacks(sendAway);
        if (!focused || !on) return;
        for (int ms : new int[] {0, 250, 800, 2000}) postDelayed(sendAway, ms);
    }

    private void finishHide(boolean slide) {
        handover = false;
        bars(false);
        keys.animate().cancel();
        if (slide) {
            keys.animate().translationY(keys.keysHeight()).setDuration(150).setListener(new AnimatorListenerAdapter() {
                private boolean cancelled;
                @Override public void onAnimationCancel(Animator a) { cancelled = true; }
                @Override public void onAnimationEnd(Animator a) { if (!cancelled && !on) keys.setVisibility(GONE); }
            }).start();
        } else keys.setVisibility(GONE);
        requestLayout();
    }

    private void closeKeys() {
        hideKeys(false);
        web.evaluateJavascript("window.__lk&&__lk.closed()", null);
    }

    /** The navigation bar takes the keyboard's colour while it is up. */
    private void bars(boolean up) {
        try {
            if (up && !navSaved) {
                navColor = activity.getWindow().getNavigationBarColor();
                navSaved = true;
                activity.getWindow().setNavigationBarColor(LiraKeyboard.BG);
            } else if (!up && navSaved) {
                navSaved = false;
                activity.getWindow().setNavigationBarColor(navColor);
            }
        } catch (Throwable ignored) {}
    }

    @Override public boolean dispatchKeyEvent(KeyEvent e) {
        if (on && e.getKeyCode() == KeyEvent.KEYCODE_BACK) {
            if (e.getAction() == KeyEvent.ACTION_UP && !e.isCanceled()) closeKeys();
            return true;
        }
        return super.dispatchKeyEvent(e);
    }

    // ------------------------------------------------------------------ layout

    @Override protected void onConfigurationChanged(Configuration c) {
        super.onConfigurationChanged(c);
        fullHeight = 0;
        keys.cancelTouches();
    }

    @Override protected void onMeasure(int ws, int hs) {
        int w = MeasureSpec.getSize(ws), h = MeasureSpec.getSize(hs);
        if (w != lastWidth) { lastWidth = w; fullHeight = 0; }
        fullHeight = Math.max(fullHeight, h);
        ime = fullHeight - h;
        if (ime < fullHeight / 8) ime = 0;
        if (handover && ime > 0) { handover = false; bars(false); keys.setVisibility(GONE); }
        keys.setRoom(w, fullHeight);
        keys.measure(MeasureSpec.makeMeasureSpec(w, MeasureSpec.EXACTLY), MeasureSpec.makeMeasureSpec(keys.viewHeight(), MeasureSpec.EXACTLY));
        web.measure(MeasureSpec.makeMeasureSpec(w, MeasureSpec.EXACTLY), MeasureSpec.makeMeasureSpec(h - taken(), MeasureSpec.EXACTLY));
        setMeasuredDimension(w, h);
    }

    /** How much of the page's room Lira's keyboard takes; the system keyboard's part is already gone. */
    private int taken() { return on || handover ? Math.max(0, keys.keysHeight() - ime) : 0; }

    @Override protected void onLayout(boolean changed, int l, int t, int r, int b) {
        int w = r - l, h = b - t, th = h - taken();
        web.layout(0, 0, w, th);
        pageHeight = th;
        int top = (on || handover ? th : h - keys.keysHeight()) - (keys.viewHeight() - keys.keysHeight());
        keys.layout(0, top, w, top + keys.viewHeight());
        tellIme();
    }

    private boolean imeUp() {
        if (ime > 0) return true;
        if (Build.VERSION.SDK_INT < 30) return false;
        WindowInsets in = getRootWindowInsets();
        return in != null && in.isVisible(WindowInsets.Type.ime());
    }

    private void tellIme() {
        boolean shown = imeUp();
        if (shown == imeShown) return;
        imeShown = shown;
        web.evaluateJavascript("window.__lk&&__lk.ime(" + shown + ")", null);
    }

    @Override public WindowInsets onApplyWindowInsets(WindowInsets in) {
        post(new Runnable() { @Override public void run() { tellIme(); } });
        return super.onApplyWindowInsets(in);
    }
}
