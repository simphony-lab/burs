package com.local.simple.notes;

import android.content.Context;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputConnection;
import android.webkit.WebView;

/** The page's WebView. While Lira's own keyboard is up, the system keyboard gets no text field at all. */
public class LiraWebView extends WebView {
    boolean ownKeys;

    public LiraWebView(Context c) { super(c); }

    @Override public boolean onCheckIsTextEditor() { return !ownKeys && super.onCheckIsTextEditor(); }

    @Override public InputConnection onCreateInputConnection(EditorInfo out) {
        if (ownKeys) return null;
        return super.onCreateInputConnection(out);
    }
}
