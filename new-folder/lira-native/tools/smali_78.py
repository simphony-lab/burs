# Lira 7.8.0: MainActivity uses LiraWebView and shows it through LiraShell (Lira's own keyboard).
# usage: python3 smali_78.py MainActivity.smali
import re
import sys
f = sys.argv[1]
s = open(f, encoding='utf-8').read()
a = s.index('.method protected onCreate(Landroid/os/Bundle;)V')
b = s.index('.end method', a)
m = s[a:b]


def once(old, new):
    global m
    assert m.count(old) == 1, (old, m.count(old))
    m = m.replace(old, new)


once('new-instance v0, Landroid/webkit/WebView;', 'new-instance v0, Lcom/local/simple/notes/LiraWebView;')
once('invoke-direct {v0, p0}, Landroid/webkit/WebView;-><init>(Landroid/content/Context;)V',
     'invoke-direct {v0, p0}, Lcom/local/simple/notes/LiraWebView;-><init>(Landroid/content/Context;)V')
once('invoke-virtual {p0, v0}, Landroid/app/Activity;->setContentView(Landroid/view/View;)V',
     'invoke-static {p0, v0}, Lcom/local/simple/notes/LiraShell;->show(Landroid/app/Activity;Landroid/webkit/WebView;)V')
open(f, 'w', encoding='utf-8').write(s[:a] + m + s[b:])
print('ok')
