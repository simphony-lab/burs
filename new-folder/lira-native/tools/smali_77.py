# Lira 7.7.0 — WebView setup in MainActivity.smali:
#  * opaque graphite background (#0b0b0e) instead of transparent: same look, but the system no longer
#    has to blend a transparent WebView over the window on every frame;
#  * setOffscreenPreRaster(true): the page stays rasterised while Lira is in the background, so coming
#    back shows it at once (a single full-screen WebView, as the Android docs recommend for this mode).
# usage: python3 smali_77.py MainActivity.smali
import sys
p = sys.argv[1]
s = open(p, encoding='utf-8').read()


def once(old, new):
    global s
    assert s.count(old) == 1, (old[:60], s.count(old))
    s = s.replace(old, new)


once('    const/4 v1, 0x0\n\n    invoke-virtual {v0, v1}, Landroid/webkit/WebView;->setBackgroundColor(I)V',
     '    const v1, -0xf4f4f2\n\n    invoke-virtual {v0, v1}, Landroid/webkit/WebView;->setBackgroundColor(I)V')
once('    invoke-virtual {v1, v2}, Landroid/webkit/WebSettings;->setDomStorageEnabled(Z)V\n',
     '    invoke-virtual {v1, v2}, Landroid/webkit/WebSettings;->setDomStorageEnabled(Z)V\n\n'
     '    invoke-virtual {v1, v2}, Landroid/webkit/WebSettings;->setOffscreenPreRaster(Z)V\n')
open(p, 'w', encoding='utf-8').write(s)
print('ok')
