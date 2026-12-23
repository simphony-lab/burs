package com.local.simple.notes;

import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.provider.Settings;
import android.util.SparseArray;
import android.view.HapticFeedbackConstants;
import android.view.MotionEvent;
import android.view.View;
import android.view.inputmethod.InputMethodInfo;
import android.view.inputmethod.InputMethodManager;
import android.webkit.ValueCallback;

import org.json.JSONObject;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;

/**
 * Lira's own keyboard: flat, dark, keys where Gboard has them. It is one plain view, so a key lights up
 * at once whatever the page is doing. It remembers nothing you type — only the chosen language.
 * The view is a little taller than the keyboard: the clear strip on top is where key previews appear.
 */
public class LiraKeyboard extends View {
    interface Host {
        void js(String code, ValueCallback<String> done);
        void toSystem();
        void close();
    }

    static final int BG = 0xff17171b;
    private static final int KEY = 0xff38383e, KEY_FN = 0xff27272c, KEY_DOWN = 0xff55555d, POP = 0xff4a4a52,
            TEXT = 0xfff5f5f7, SUB = 0xffa4a4ad, ACCENT = 0xffededf2, ON_ACCENT = 0xff121216;

    // Function keys; everything else is text.
    static final int CHAR = 0, SHIFT = 1, DEL = 2, SYM = 3, SYM2 = 4, ABC = 5, LANG = 6, SPACE = 7, ENTER = 8, SYSTEM = 9, HIDE = 10;

    static final int PAGE_ABC = 0, PAGE_SYM = 1, PAGE_SYM2 = 2, PAGE_NUM = 3;
    static final int SHIFT_OFF = 0, SHIFT_ONCE = 1, SHIFT_LOCK = 2;
    static final int LONG_MS = 340, REPEAT_WAIT_MS = 380, DOUBLE_MS = 300;

    static final class Key {
        final int code;
        final String text;
        final RectF hit = new RectF(), box = new RectF();
        Key(int code, String text) { this.code = code; this.text = text; }
    }

    private static final class Touch {
        Key key;
        float x0, y0, x, y;
        long down;
        boolean done;      // the key has already acted (or was given up)
        boolean moving;    // space is moving the caret / backspace is picking words
        int steps;
        String[] alts;
        int alt;
    }

    private final Host host;
    private final SharedPreferences prefs;
    private final Handler h = new Handler(Looper.getMainLooper());
    private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG), t = new Paint(Paint.ANTI_ALIAS_FLAG), line = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path path = new Path();
    private final RectF r = new RectF();
    private final SparseArray<Touch> touches = new SparseArray<Touch>();
    private final float dp;

    private final ArrayList<Key> keys = new ArrayList<Key>();
    private int page = PAGE_ABC, shift = SHIFT_OFF;
    private boolean ru, numeric, autoCaps;
    private String dot = ",", enter = "nl", systemName = "";
    private long lastShift;
    private float width, strip, rowNum, row, side, popRoom;
    private int preview = -1;

    LiraKeyboard(Context c, Host host) {
        super(c);
        this.host = host;
        dp = c.getResources().getDisplayMetrics().density;
        prefs = c.getSharedPreferences("lira_keyboard", Context.MODE_PRIVATE);
        ru = !"en".equals(prefs.getString("lang", "ru"));
        t.setTextAlign(Paint.Align.CENTER);
        t.setTypeface(Typeface.create("sans-serif", Typeface.NORMAL));
        line.setStyle(Paint.Style.STROKE);
        line.setStrokeCap(Paint.Cap.ROUND);
        line.setStrokeJoin(Paint.Join.ROUND);
        setHapticFeedbackEnabled(true);
        setContentDescription("Клавиатура Лиры");
    }

    // ------------------------------------------------------------------ sizes

    void setRoom(int w, int screenH) {
        float full = screenH, want = (36 + 44 + 4 * 54 + 6) * dp, k = Math.min(1f, full * .52f / want);
        float s = 36 * dp * Math.max(.8f, k), n = 44 * dp * k, rr = 54 * dp * k;
        if (w == width && s == strip && rr == row) return;
        width = w; strip = s; rowNum = n; row = rr;
        side = 3 * dp; popRoom = 58 * dp;
        build();
    }

    int keysHeight() { return Math.round(strip + rowNum + 4 * row + 6 * dp); }
    int viewHeight() { return keysHeight() + Math.round(popRoom); }

    // ------------------------------------------------------------------ state

    void setField(boolean numeric, String dot, String enter, boolean caps) {
        this.dot = dot;
        this.enter = enter;
        autoCaps = caps;
        int want = numeric ? PAGE_NUM : PAGE_ABC;
        if (this.numeric != numeric || page != want) { this.numeric = numeric; page = want; }
        if (shift != SHIFT_LOCK) shift = caps ? SHIFT_ONCE : SHIFT_OFF;
        build();
    }

    void setAutoCaps(boolean v) {
        autoCaps = v;
        if (shift == SHIFT_LOCK || page != PAGE_ABC) return;
        int s = v ? SHIFT_ONCE : SHIFT_OFF;
        if (s != shift) { shift = s; invalidate(); }
    }

    void reset() {
        cancelTouches();
        systemName = systemKeyboardName();
        if (shift == SHIFT_LOCK) shift = autoCaps ? SHIFT_ONCE : SHIFT_OFF;
        invalidate();
    }

    void cancelTouches() {
        h.removeCallbacksAndMessages(null);
        touches.clear();
        preview = -1;
        invalidate();
    }

    private String systemKeyboardName() {
        try {
            String id = Settings.Secure.getString(getContext().getContentResolver(), Settings.Secure.DEFAULT_INPUT_METHOD);
            InputMethodManager m = (InputMethodManager) getContext().getSystemService(Context.INPUT_METHOD_SERVICE);
            for (InputMethodInfo i : m.getEnabledInputMethodList()) {
                if (!i.getId().equals(id)) continue;
                String s = String.valueOf(i.loadLabel(getContext().getPackageManager()));
                if (s.length() > 0 && s.length() <= 14) return s;
            }
        } catch (Throwable ignored) {}
        return "Обычная";
    }

    // ------------------------------------------------------------------ layout of keys

    private static final String[] RU = {"йцукенгшщзх", "фывапролджэ", "ячсмитьбю"};
    private static final String[] EN = {"qwertyuiop", "asdfghjkl", "zxcvbnm"};
    private static final String DIGITS = "1234567890";
    private static final String[] S1 = {"%=~№«»—…[]", "1234567890", "@#₼_&-+()/", "*\"':;!?"};
    private static final String[] S2 = {"1234567890", "~`|•√π÷×§∆", "£¢€¥^°={}\\", "%©®™✓[]"};

    private void add(Key k, float x, float y, float w, float hgt) {
        k.hit.set(x, y, x + w, y + hgt);
        k.box.set(x + side, y + 5 * dp, x + w - side, y + hgt - 5 * dp);
        keys.add(k);
    }

    private void chars(String s, float x, float y, float w, float hgt) {
        for (int i = 0; i < s.length(); i++) add(new Key(CHAR, s.substring(i, i + 1)), x + i * w, y, w, hgt);
    }

    private void build() {
        keys.clear();
        if (width <= 0) return;
        float y = popRoom, w = width - 2 * side, x = side;
        add(new Key(HIDE, ""), x, y, 56 * dp, strip);
        add(new Key(SYSTEM, ""), x + w - 132 * dp, y, 132 * dp, strip);
        y += strip;
        if (page == PAGE_NUM) {
            float hh = (rowNum + 4 * row) / 4, a = w * .27f, b = w - 3 * a;
            String[] rows = {"123", "456", "789"};
            for (int i = 0; i < 3; i++) chars(rows[i], x, y + i * hh, a, hh);
            add(new Key(CHAR, dot), x, y + 3 * hh, a, hh);
            add(new Key(CHAR, "0"), x + a, y + 3 * hh, a, hh);
            add(new Key(CHAR, ".".equals(dot) ? "," : "."), x + 2 * a, y + 3 * hh, a, hh);
            add(new Key(CHAR, "-"), x + 3 * a, y, b, hh);
            add(new Key(SPACE, " "), x + 3 * a, y + hh, b, hh);
            add(new Key(DEL, ""), x + 3 * a, y + 2 * hh, b, hh);
            add(new Key(ENTER, ""), x + 3 * a, y + 3 * hh, b, hh);
            invalidate();
            return;
        }
        String[] s = page == PAGE_SYM ? S1 : S2;
        String top = page == PAGE_ABC ? DIGITS : s[0];
        chars(top, x, y, w / 10, rowNum);
        y += rowNum;
        if (page == PAGE_ABC) {
            String[] q = ru ? RU : EN;
            float u = w / q[0].length();
            chars(q[0], x, y, u, row);
            y += row;
            chars(q[1], x + (w - u * q[1].length()) / 2, y, u, row);
            // the outer letters of a shorter row also take the empty edge
            if (q[1].length() < q[0].length()) { keys.get(keys.size() - q[1].length()).hit.left = 0; keys.get(keys.size() - 1).hit.right = width; }
            y += row;
            float f = (w - u * q[2].length()) / 2;
            add(new Key(SHIFT, ""), x, y, f, row);
            chars(q[2], x + f, y, u, row);
            add(new Key(DEL, ""), x + w - f, y, f, row);
        } else {
            float u = w / 10;
            chars(s[1], x, y, u, row);
            y += row;
            chars(s[2], x, y, u, row);
            y += row;
            add(new Key(page == PAGE_SYM ? SYM2 : SYM, page == PAGE_SYM ? "=\\<" : "?123"), x, y, u * 1.5f, row);
            chars(s[3], x + u * 1.5f, y, u, row);
            add(new Key(DEL, ""), x + u * 8.5f, y, u * 1.5f, row);
        }
        y += row;
        float u = w / 10;
        add(new Key(page == PAGE_ABC ? SYM : ABC, page == PAGE_ABC ? "?123" : ru ? "АБВ" : "ABC"), x, y, u * 1.5f, row);
        add(new Key(CHAR, ","), x + u * 1.5f, y, u, row);
        add(new Key(LANG, ""), x + u * 2.5f, y, u, row);
        add(new Key(SPACE, " "), x + u * 3.5f, y, u * 4, row);
        add(new Key(CHAR, "."), x + u * 7.5f, y, u, row);
        add(new Key(ENTER, ""), x + u * 8.5f, y, u * 1.5f, row);
        invalidate();
    }

    private static final HashMap<String, String> ALTS = new HashMap<String, String>();
    static {
        String[] a = {"е", "ё", "ь", "ъ", ".", ",?!:;…", ",", ";:", "-", "—–·", "\"", "«»“”„", "'", "’‘", "₼", "$€₽₺£", "?", "¿", "!", "¡", "+", "±", "(", "[{<", ")", "]}>", "/", "\\",
                "0", "°", "1", "¹½", "2", "²", "3", "³", "%", "‰", "=", "≈≠", "*", "×", "•", "♪", "e", "éèêëə", "a", "áàâäãåæ", "o", "óòôöõø", "u", "úùûü", "i", "íìîïı", "c", "ç", "s", "ßş", "n", "ñ", "y", "ýÿ", "g", "ğ"};
        for (int i = 0; i < a.length; i += 2) ALTS.put(a[i], a[i + 1]);
    }

    private String[] alts(Key k) {
        String s = k.code == CHAR ? ALTS.get(k.text) : null;
        if (s == null || page == PAGE_NUM) return null;
        String[] out = new String[s.length()];
        for (int i = 0; i < out.length; i++) out[i] = cased(s.substring(i, i + 1));
        return out;
    }

    private String cased(String s) {
        if (page != PAGE_ABC || shift == SHIFT_OFF || "ß".equals(s) || "ı".equals(s)) return s;
        return s.toUpperCase(Locale.ROOT);
    }

    Key at(float x, float y) {
        Key best = null;
        float bd = Float.MAX_VALUE;
        for (Key k : keys) {
            if (k.hit.contains(x, y)) return k;
            float dx = Math.max(0, Math.max(k.hit.left - x, x - k.hit.right)), dy = Math.max(0, Math.max(k.hit.top - y, y - k.hit.bottom));
            float d = dx * dx + dy * dy;
            if (k.code != HIDE && k.code != SYSTEM && y > popRoom + strip && d < bd) { bd = d; best = k; }
        }
        return best;
    }

    // ------------------------------------------------------------------ touch

    @Override public boolean onTouchEvent(MotionEvent e) {
        int i = e.getActionIndex(), id = e.getPointerId(i);
        switch (e.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                if (e.getY() < popRoom) return false; // the clear strip belongs to the page
                getParent().requestDisallowInterceptTouchEvent(true);
                cancelTouches();
                press(id, e.getX(), e.getY());
                return true;
            case MotionEvent.ACTION_POINTER_DOWN:
                // Fast typing: the next finger lands before the first one is up, so the first key counts now.
                for (int j = 0; j < touches.size(); j++) finish(touches.valueAt(j));
                press(id, e.getX(i), e.getY(i));
                return true;
            case MotionEvent.ACTION_MOVE:
                for (int j = 0; j < e.getPointerCount(); j++) {
                    Touch q = touches.get(e.getPointerId(j));
                    if (q != null) move(q, e.getX(j), e.getY(j));
                }
                return true;
            case MotionEvent.ACTION_POINTER_UP:
            case MotionEvent.ACTION_UP: {
                Touch q = touches.get(id);
                if (q != null) {
                    finish(q);
                    touches.remove(id);
                    if (preview == id) preview = -1;
                }
                invalidate();
                return true;
            }
            case MotionEvent.ACTION_CANCEL:
                cancelTouches();
                return true;
        }
        return true;
    }

    private void press(final int id, float x, float y) {
        final Key k = at(x, y);
        if (k == null) return;
        final Touch q = new Touch();
        q.key = k; q.x0 = q.x = x; q.y0 = q.y = y; q.down = SystemClock.uptimeMillis();
        touches.put(id, q);
        preview = id;
        performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP);
        if (k.code == SHIFT) {
            long now = q.down;
            shift = shift == SHIFT_LOCK ? SHIFT_OFF : now - lastShift < DOUBLE_MS && lastShift > 0 ? SHIFT_LOCK : shift == SHIFT_ONCE ? SHIFT_OFF : SHIFT_ONCE;
            lastShift = shift == SHIFT_LOCK ? 0 : now;
            q.done = true;
        } else if (k.code == DEL) {
            js("del()");
            h.postDelayed(new Runnable() {
                int n;
                @Override public void run() {
                    if (touches.get(id) != q || q.moving) return;
                    q.done = true;
                    js(++n > 24 ? "delw()" : "del()");
                    h.postDelayed(this, n > 24 ? 130 : 48);
                }
            }, REPEAT_WAIT_MS);
        } else {
            final String[] a = alts(k);
            if (a != null) h.postDelayed(new Runnable() {
                @Override public void run() {
                    if (touches.get(id) != q || q.done || q.moving) return;
                    q.alts = a;
                    performHapticFeedback(HapticFeedbackConstants.LONG_PRESS);
                    pickAlt(q);
                    invalidate();
                }
            }, LONG_MS);
        }
        invalidate();
    }

    private void move(Touch q, float x, float y) {
        q.x = x; q.y = y;
        if (q.alts != null) { pickAlt(q); return; }
        float dx = x - q.x0;
        if (q.key.code == SPACE && page != PAGE_NUM) {
            if (!q.moving && Math.abs(dx) > 16 * dp) { q.moving = true; q.x0 = x; q.steps = 0; invalidate(); return; }
            if (q.moving) {
                int s = Math.round((x - q.x0) / (9 * dp));
                if (s != q.steps) { js("cur(" + (s - q.steps) + ")"); q.steps = s; performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK); }
            }
        } else if (q.key.code == DEL && !q.done) {
            if (!q.moving && dx < -26 * dp) { q.moving = true; }
            if (q.moving) {
                int s = Math.max(0, Math.round(-dx / (26 * dp)));
                if (s != q.steps) { js("selw(" + (s - q.steps) + ")"); q.steps = s; performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK); }
            }
        }
    }

    private void finish(Touch q) {
        if (q.key.code == DEL) { if (q.moving) js("dels()"); q.done = true; return; }
        if (q.done) return;
        q.done = true;
        if (q.moving) return;
        Key k = q.key;
        if (q.alts != null) { text(q.alts[q.alt]); return; }
        switch (k.code) {
            case CHAR: text(cased(k.text)); break;
            case SPACE: js("t(' ')"); if (page == PAGE_SYM || page == PAGE_SYM2) to(PAGE_ABC); break;
            case ENTER: js("enter()"); break;
            case SYM: to(PAGE_SYM); break;
            case SYM2: to(PAGE_SYM2); break;
            case ABC: to(PAGE_ABC); break;
            case LANG:
                ru = !ru;
                prefs.edit().putString("lang", ru ? "ru" : "en").apply();
                to(PAGE_ABC);
                break;
            case SYSTEM: if (inside(q)) host.toSystem(); break;
            case HIDE: if (inside(q)) host.close(); break;
            default: break;
        }
    }

    private boolean inside(Touch q) { return q.key.hit.contains(q.x, q.y); }

    private void to(int pg) {
        page = pg;
        if (pg == PAGE_ABC && shift != SHIFT_LOCK) shift = autoCaps ? SHIFT_ONCE : SHIFT_OFF;
        build();
    }

    private void text(String s) {
        js("t(" + JSONObject.quote(s) + ")");
        if (shift == SHIFT_ONCE) { shift = SHIFT_OFF; autoCaps = false; }
        invalidate();
    }

    private int answers;

    /** Runs one edit in the page; the answer says whether the next letter starts a sentence. */
    private void js(String call) {
        final int mine = ++answers;
        host.js("window.__lk?__lk." + call + ":null", new ValueCallback<String>() {
            @Override public void onReceiveValue(String v) {
                if (mine != answers) return;
                if ("true".equals(v)) setAutoCaps(true);
                else if ("false".equals(v)) setAutoCaps(false);
            }
        });
    }

    private float altWidth() { return 44 * dp; }

    private float altLeft(Touch q) {
        float w = altWidth() * q.alts.length;
        return Math.max(side, Math.min(width - side - w, q.key.box.centerX() - altWidth() / 2));
    }

    private void pickAlt(Touch q) {
        int i = (int) Math.floor((q.x - altLeft(q)) / altWidth());
        i = Math.max(0, Math.min(q.alts.length - 1, i));
        if (i != q.alt) { q.alt = i; performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK); invalidate(); }
    }

    // ------------------------------------------------------------------ drawing

    private boolean held(Key k) {
        for (int i = 0; i < touches.size(); i++) if (touches.valueAt(i).key == k) return true;
        return false;
    }

    private void label(Canvas c, String s, RectF b, float size, int color, boolean bold) {
        t.setTextSize(size);
        t.setFakeBoldText(bold);
        t.setColor(color);
        c.drawText(s, b.centerX(), b.centerY() - (t.descent() + t.ascent()) / 2, t);
    }

    @Override protected void onDraw(Canvas c) {
        p.setColor(BG);
        c.drawRect(0, popRoom, width, getHeight(), p);
        float k = row / (54 * dp), rad = 7 * dp;
        for (Key q : keys) {
            boolean down = held(q), fn = q.code != CHAR && q.code != SPACE, bare = q.code == HIDE || q.code == SYSTEM;
            if (bare) {
                if (q.code == SYSTEM) drawSystem(c, q, down); else drawHide(c, q, down);
                continue;
            }
            int bg = fn ? KEY_FN : KEY, fg = TEXT;
            if (q.code == ENTER || (q.code == SHIFT && shift != SHIFT_OFF)) { bg = ACCENT; fg = ON_ACCENT; }
            if (down) bg = q.code == ENTER || (q.code == SHIFT && shift != SHIFT_OFF) ? 0xffc9c9d1 : KEY_DOWN;
            p.setColor(bg);
            c.drawRoundRect(q.box, rad, rad, p);
            switch (q.code) {
                case CHAR: {
                    boolean digit = page == PAGE_NUM;
                    label(c, cased(q.text), q.box, (digit ? 27 : q.hit.height() < row - 1 ? 19 : 23) * dp * k, fg, false);
                    break;
                }
                case SPACE: label(c, page == PAGE_NUM ? "␣" : ru ? "Русский" : "English", q.box, (page == PAGE_NUM ? 22 : 13.5f) * dp * k, SUB, false); break;
                case SYM: case SYM2: case ABC: label(c, q.text, q.box, 15 * dp * k, fg, false); break;
                case SHIFT: drawShift(c, q.box, fg, k); break;
                case DEL: drawDel(c, q.box, fg, k); break;
                case LANG: drawGlobe(c, q.box, fg, k); break;
                case ENTER: drawEnter(c, q.box, fg, k); break;
                default: break;
            }
        }
        for (int i = 0; i < touches.size(); i++) {
            Touch q = touches.valueAt(i);
            if (q.alts != null && !q.done) drawAlts(c, q);
            else if (touches.keyAt(i) == preview && q.key.code == CHAR && page != PAGE_NUM && !q.done) drawPreview(c, q.key, k);
        }
    }

    private void drawPreview(Canvas c, Key q, float k) {
        float w = Math.max(q.box.width() + 10 * dp, 40 * dp), x = Math.max(side, Math.min(width - side - w, q.box.centerX() - w / 2));
        r.set(x, q.box.top - 54 * dp, x + w, q.box.top - 4 * dp);
        p.setColor(POP);
        c.drawRoundRect(r, 10 * dp, 10 * dp, p);
        label(c, cased(q.text), r, 30 * dp, TEXT, false);
    }

    private void drawAlts(Canvas c, Touch q) {
        float w = altWidth(), x = altLeft(q);
        r.set(x, q.key.box.top - 54 * dp, x + w * q.alts.length, q.key.box.top - 4 * dp);
        p.setColor(POP);
        c.drawRoundRect(r, 10 * dp, 10 * dp, p);
        float top = r.top, bottom = r.bottom;
        for (int i = 0; i < q.alts.length; i++) {
            r.set(x + i * w + 3 * dp, top + 4 * dp, x + (i + 1) * w - 3 * dp, bottom - 4 * dp);
            if (i == q.alt) { p.setColor(ACCENT); c.drawRoundRect(r, 8 * dp, 8 * dp, p); }
            label(c, q.alts[i], r, 25 * dp, i == q.alt ? ON_ACCENT : TEXT, false);
        }
    }

    private void drawShift(Canvas c, RectF b, int color, float k) {
        float x = b.centerX(), y = b.centerY(), u = dp * k;
        path.reset();
        path.moveTo(x, y - 9 * u); path.lineTo(x + 8.5f * u, y); path.lineTo(x + 4 * u, y); path.lineTo(x + 4 * u, y + 6 * u);
        path.lineTo(x - 4 * u, y + 6 * u); path.lineTo(x - 4 * u, y); path.lineTo(x - 8.5f * u, y); path.close();
        line.setColor(color); line.setStrokeWidth(1.8f * u);
        if (shift != SHIFT_OFF) { p.setColor(color); c.drawPath(path, p); }
        c.drawPath(path, line);
        if (shift == SHIFT_LOCK) c.drawLine(x - 4 * u, y + 10 * u, x + 4 * u, y + 10 * u, line);
    }

    private void drawDel(Canvas c, RectF b, int color, float k) {
        float x = b.centerX() + dp, y = b.centerY(), u = dp * k;
        path.reset();
        path.moveTo(x - 11 * u, y); path.lineTo(x - 4.5f * u, y - 7 * u); path.lineTo(x + 9 * u, y - 7 * u); path.lineTo(x + 9 * u, y + 7 * u); path.lineTo(x - 4.5f * u, y + 7 * u); path.close();
        line.setColor(color); line.setStrokeWidth(1.8f * u);
        c.drawPath(path, line);
        c.drawLine(x - .5f * u, y - 3 * u, x + 5 * u, y + 3 * u, line);
        c.drawLine(x + 5 * u, y - 3 * u, x - .5f * u, y + 3 * u, line);
    }

    private void drawGlobe(Canvas c, RectF b, int color, float k) {
        float x = b.centerX(), y = b.centerY(), u = 9 * dp * k;
        line.setColor(color); line.setStrokeWidth(1.6f * dp * k);
        c.drawCircle(x, y, u, line);
        r.set(x - u * .45f, y - u, x + u * .45f, y + u);
        c.drawOval(r, line);
        c.drawLine(x - u, y, x + u, y, line);
    }

    private void drawEnter(Canvas c, RectF b, int color, float k) {
        float x = b.centerX(), y = b.centerY(), u = dp * k;
        line.setColor(color); line.setStrokeWidth(2.1f * u);
        path.reset();
        if ("nl".equals(enter)) {
            path.moveTo(x + 9 * u, y - 6 * u); path.lineTo(x + 9 * u, y + 2 * u); path.lineTo(x - 8 * u, y + 2 * u);
            path.moveTo(x - 3 * u, y - 3 * u); path.lineTo(x - 8 * u, y + 2 * u); path.lineTo(x - 3 * u, y + 7 * u);
        } else if ("next".equals(enter)) {
            path.moveTo(x - 9 * u, y); path.lineTo(x + 5 * u, y);
            path.moveTo(x, y - 5 * u); path.lineTo(x + 5 * u, y); path.lineTo(x, y + 5 * u);
            path.moveTo(x + 9 * u, y - 6 * u); path.lineTo(x + 9 * u, y + 6 * u);
        } else {
            path.moveTo(x - 8 * u, y); path.lineTo(x - 2.5f * u, y + 6 * u); path.lineTo(x + 8.5f * u, y - 6 * u);
        }
        c.drawPath(path, line);
    }

    private void drawHide(Canvas c, Key q, boolean down) {
        float x = q.hit.left + 24 * dp, y = q.hit.centerY();
        line.setColor(down ? TEXT : SUB); line.setStrokeWidth(2 * dp);
        path.reset();
        path.moveTo(x - 7 * dp, y - 3 * dp); path.lineTo(x, y + 4 * dp); path.lineTo(x + 7 * dp, y - 3 * dp);
        c.drawPath(path, line);
    }

    /** The small button on the right: back to the system keyboard. */
    private void drawSystem(Canvas c, Key q, boolean down) {
        t.setTextSize(12.5f * dp);
        t.setFakeBoldText(true);
        float tw = t.measureText(systemName), hh = 13 * dp, w = tw + 42 * dp, right = q.hit.right - 3 * dp, y = q.hit.centerY();
        r.set(right - w, y - hh, right, y + hh);
        p.setColor(down ? KEY_DOWN : KEY_FN);
        c.drawRoundRect(r, hh, hh, p);
        t.setColor(TEXT);
        c.drawText(systemName, right - 12 * dp - tw / 2, y - (t.descent() + t.ascent()) / 2, t);
        drawBoard(c, r.left + 19 * dp, y, SUB);
    }

    private void drawBoard(Canvas c, float x, float y, int color) {
        line.setColor(color); line.setStrokeWidth(1.4f * dp);
        r.set(x - 8 * dp, y - 5.5f * dp, x + 8 * dp, y + 5.5f * dp);
        c.drawRoundRect(r, 2 * dp, 2 * dp, line);
        for (int i = -1; i <= 1; i++) c.drawPoint(x + i * 4 * dp, y - 1.5f * dp, line);
        c.drawLine(x - 3 * dp, y + 2.3f * dp, x + 3 * dp, y + 2.3f * dp, line);
    }

    // ------------------------------------------------------------------ tests

    List<Key> keysForTest() { return keys; }
    int shiftForTest() { return shift; }
    int pageForTest() { return page; }
    float popForTest() { return popRoom; }
}
