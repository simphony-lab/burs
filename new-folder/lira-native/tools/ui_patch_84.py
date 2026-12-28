# Lira 7.8.1 — only the version; the keyboard's comma and globe changed places in LiraKeyboard.java.
# usage: python3 -I ui_patch_84.py lira_7_8_0.html lira_7_8_1.html
import sys
s = open(sys.argv[1], encoding='utf-8', newline='').read()
a = "v8Version='7.8.0'"
assert s.count(a) == 1, s.count(a)
open(sys.argv[2], 'w', encoding='utf-8', newline='').write(s.replace(a, "v8Version='7.8.1'"))
