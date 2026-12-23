# Lira 7.6.1 — the old scrolling bottom strip is back (every section, one tap away);
# the 5-tab bar with its lens and the sub-tabs inside sections are removed.
# usage: python3 ui_patch_81.py app80.html app81.html
import sys
src, dst = sys.argv[1:3]
s = open(src, encoding='utf-8').read()


def once(old, new):
    global s
    assert s.count(old) == 1, (old[:70], s.count(old))
    s = s.replace(old, new)


def cut(start, end, keep_end=True):
    global s
    assert s.count(start) == 1, start[:60]
    a = s.index(start)
    b = s.index(end, a)
    s = s[:a] + s[b if keep_end else b + len(end):]


once("v8Version='7.6.0'", "v8Version='7.6.1'")
# 7.6.0 tab bar + sub-tab styles -> back to the 7.5 floating strip rules
cut('/* ---- tab bar: 5 sections, a glass lens slides between them ---- */', '/* ---- sheets, dialogs, toasts ---- */')
once('@media (prefers-reduced-motion:reduce){.nav-ind,.subnav-thumb{transition:none}}\n', '')
# 7.6.0 renderNav/render overrides -> the 7.5 renderNav is used again
cut('/* ---- 5 tabs with sub-tabs inside each section ---- */', "window.addEventListener('resize',function(){if(S)renderNav()});\n", keep_end=False)
# the strip is denser again so labels stay readable over the page, like in 7.5
once('</style>\n</head>', ':root,:root[data-theme]{--navbg:rgba(22,22,26,.82)}\n</style>\n</head>')
# old bug: the strip centred the current item before Лимиты/План-лист were inserted,
# so Дни, Заметки and Ещё could end up off-screen; centre it once all buttons are there
once('\ninit();\n})();', '''
var v81OldRenderNav=renderNav;renderNav=function(){v81OldRenderNav();var nav=$('navigation'),c=nav&&nav.querySelector('[aria-current="page"]');
 if(c){var nr=nav.getBoundingClientRect(),cr=c.getBoundingClientRect();nav.scrollLeft+=cr.left-nr.left+cr.width/2-nr.width/2}};
init();
})();''')
for keep in ('/* ---- sheets, dialogs, toasts ---- */', '/* ---- home ---- */', '/* ---- rows, icons, progress ---- */', '.cat-chip:active'):
    assert s.count(keep) == 1, keep
assert 'v80Groups' not in s and 'subnav' not in s and 'nav-ind' not in s
open(dst, 'w', encoding='utf-8').write(s)
print('ok', len(s))
