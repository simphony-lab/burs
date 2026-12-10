# Lira 7.6.0 — "Liquid Glass": a full visual redesign on a grey palette (translucent blurred
# glass, edge highlights, glare, dimming), an iOS-style 5-tab bar with a sliding glass lens and
# glass sub-tabs inside sections, Onest font embedded locally, the purple theme removed, plus
# deleting operations with balance rollback and undo.
# usage: python3 ui_patch_80.py app78.html app80.html ../assets/fonts ui_ops_79.js
import sys, base64, os
src, dst, fonts, v79js = sys.argv[1:5]
s = open(src, encoding='utf-8').read()


def once(old, new):
    global s
    assert s.count(old) == 1, (old[:70], s.count(old))
    s = s.replace(old, new)


def b64(name):
    return base64.b64encode(open(os.path.join(fonts, name), 'rb').read()).decode()


once("font-src 'none'", "font-src data:")
once("ошибочную операцию можно исправить обратной.", "ненужную операцию можно удалить — баланс пересчитается сам.")
once("v8Version='7.5.3'", "v8Version='7.6.0'")
once('<meta name="theme-color" content="#070b20">', '<meta name="theme-color" content="#0b0b0e">')

FONT = ('@font-face{font-family:"Onest";font-style:normal;font-display:swap;font-weight:100 900;'
        'src:url(data:font/woff2;base64,' + b64('onest-cyrillic-wght-normal.woff2') + ') format("woff2");'
        'unicode-range:U+0301,U+0400-045F,U+0490-0491,U+04B0-04B1,U+2116}\n'
        '@font-face{font-family:"Onest";font-style:normal;font-display:swap;font-weight:100 900;'
        'src:url(data:font/woff2;base64,' + b64('onest-latin-wght-normal.woff2') + ') format("woff2");'
        'unicode-range:U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD}\n')

CSS = r'''
/* ======================= Lira 7.6 · Liquid Glass ======================= */
:root{--ease:cubic-bezier(.2,.8,.2,1);--spring:cubic-bezier(.2,1.25,.3,1);--r-xl:28px;--r-lg:22px}
/* one graphite palette for every theme; a theme only picks the accent */
:root,:root[data-theme]{--bg:#0b0b0e;--bg2:#18181c;--fg:#f5f5f7;--sub:#a4a4ad;--sub2:#71717a;
 --mint:#63d9b5;--pos:#63d9b5;--pink:#ff8d9b;--neg:#ff8d9b;--warn:#f4c66e;--violet:#a7b6d3;--xch:#a7b6d3;
 --glass:rgba(255,255,255,.07);--glass2:rgba(255,255,255,.11);--line:rgba(255,255,255,.08);--inputbg:rgba(0,0,0,.26);
 --base2:var(--bg2);--base3:var(--bg);--card-hi:transparent;--shadow:0 26px 54px -28px rgba(0,0,0,.9);--navbg:rgba(34,34,38,.5)}
:root,:root[data-theme="mono"]{--accent:#ededf2;--accent2:#b5b7c1;--onaccent:#121216;--amb:rgba(210,215,230,.10)}
:root[data-theme="aurora"]{--accent:#82c9ff;--accent2:#5f9fff;--onaccent:#06182b;--amb:rgba(90,160,255,.13)}
:root[data-theme="base"]{--accent:#8fe2c8;--accent2:#5cc6a7;--onaccent:#06241c;--amb:rgba(90,220,180,.10)}
:root[data-theme="yellow"]{--accent:#f2cf88;--accent2:#e6a65b;--onaccent:#2b1d05;--amb:rgba(240,180,90,.11)}
:root{--grad:linear-gradient(180deg,var(--accent),var(--accent2))}
html,body{background:var(--bg)}
body{font-family:"Onest",Roboto,-apple-system,"Segoe UI",Arial,sans-serif;letter-spacing:-.15px;-webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility;color:var(--fg)}
button,input,select,textarea{font-family:inherit}
/* ambient light for the glass to pick up, and dimming at the bottom edge */
body:before{content:'';position:fixed;inset:0;z-index:-2;pointer-events:none;background:
 radial-gradient(42% 30% at 10% 6%,rgba(255,255,255,.11),transparent 70%),
 radial-gradient(48% 34% at 98% 16%,var(--amb),transparent 72%),
 radial-gradient(55% 40% at 20% 64%,rgba(150,158,180,.09),transparent 72%),
 radial-gradient(50% 36% at 92% 90%,rgba(255,255,255,.055),transparent 72%),
 linear-gradient(180deg,#141418,#0b0b0e 50%,#060608)}
body:after{content:'';position:fixed;left:0;right:0;bottom:0;height:150px;z-index:4;pointer-events:none;background:linear-gradient(0deg,rgba(5,5,7,.94),rgba(5,5,7,.55) 45%,transparent)}
#app{position:relative;z-index:0}

/* ---- the glass material ---- */
.glass,.hero{background:linear-gradient(160deg,rgba(255,255,255,.10),rgba(255,255,255,.035) 45%,rgba(255,255,255,.055));
 -webkit-backdrop-filter:blur(24px) saturate(170%);backdrop-filter:blur(24px) saturate(170%);border:0!important;
 box-shadow:inset 0 1px 0 rgba(255,255,255,.20),inset 0 -20px 32px -26px rgba(0,0,0,.6),0 30px 60px -32px rgba(0,0,0,.95),0 3px 8px -3px rgba(0,0,0,.45)}
:where(.glass){position:relative;isolation:isolate}
/* edge highlight: light catches the top-left rim and the bottom-right corner */
.glass::after,.hero::after{content:'';position:absolute;inset:0;border-radius:inherit;padding:1px;pointer-events:none;z-index:2;display:block;width:auto;height:auto;left:0;top:0;bottom:0;right:0;
 background:linear-gradient(140deg,rgba(255,255,255,.55),rgba(255,255,255,.12) 20%,rgba(255,255,255,.02) 42%,rgba(255,255,255,0) 62%,rgba(255,255,255,.12) 86%,rgba(255,255,255,.28));
 -webkit-mask:linear-gradient(#000 0 0) content-box,linear-gradient(#000 0 0);-webkit-mask-composite:xor;mask-composite:exclude;box-shadow:none;border:0;animation:none}
/* glare across the top and a darker floor */
.glass::before,.hero::before{content:'';position:absolute;inset:0;border-radius:inherit;pointer-events:none;z-index:-1;width:auto;height:auto;left:0;top:0;right:0;bottom:0;
 background:radial-gradient(110% 60% at 12% -8%,rgba(255,255,255,.13),transparent 55%),linear-gradient(180deg,transparent 55%,rgba(0,0,0,.20));animation:none}
.panel,.wallet,.goal,.habit-card,.lim-hero,.hb-hero,.st-setup,.plan-overview,.v75-card,.lim-cta,.daily-entry,.about,.hb-card,.v6-card,.plan-empty,.daily-review,.daily-metric,.daily-balance{border-radius:var(--r-xl)}
.glass .glass{box-shadow:inset 0 1px 0 rgba(255,255,255,.14),0 10px 20px -14px rgba(0,0,0,.7)}

/* ---- header ---- */
.topbar{position:sticky;top:0;z-index:8;margin:calc(-20px - env(safe-area-inset-top)) -14px 20px;padding:calc(16px + env(safe-area-inset-top)) 16px 12px;transition:background .35s var(--ease),box-shadow .35s var(--ease)}
.topbar.scrolled{background:rgba(22,22,26,.5);-webkit-backdrop-filter:blur(26px) saturate(180%);backdrop-filter:blur(26px) saturate(180%);box-shadow:inset 0 -1px 0 rgba(255,255,255,.07),0 14px 34px -14px rgba(0,0,0,.8)}
.brand{font-size:24px;font-weight:800;letter-spacing:-1px}
.brand>span:last-child{background:linear-gradient(180deg,#fff 20%,#b9bac3);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent}
.brand>span:last-child>span{-webkit-text-fill-color:var(--accent)}
.top-pill{border:0;padding:6px 12px 6px 9px;border-radius:999px;font-size:11px;font-weight:650;background:rgba(255,255,255,.08);-webkit-backdrop-filter:blur(14px);backdrop-filter:blur(14px);box-shadow:inset 0 1px 0 rgba(255,255,255,.2),inset 0 0 0 1px rgba(255,255,255,.07)}
.top-pill svg{color:var(--accent)}
.top-date{color:var(--sub)}

/* ---- type ---- */
.kicker{color:var(--sub2);opacity:1;font-size:11px;font-weight:700;letter-spacing:.14em}
.heading{font-size:clamp(32px,9.6vw,40px);font-weight:820;letter-spacing:-1.7px;line-height:1.03;margin:6px 0 10px;color:var(--fg)}
.page-sub{color:var(--sub);font-size:13.5px;line-height:1.6}
.title-row{margin:32px 0 14px}
.title-row h2{font-size:21px;font-weight:780;letter-spacing:-.7px}
.sidenote,.subtle{color:var(--sub2)}

/* ---- controls ---- */
.primary{position:relative;overflow:hidden;border:0;border-radius:999px;min-height:56px;color:var(--onaccent);font-weight:760;letter-spacing:-.2px;
 background:linear-gradient(180deg,color-mix(in srgb,var(--accent) 92%,#fff),color-mix(in srgb,var(--accent) 80%,#000));
 box-shadow:inset 0 1px 0 rgba(255,255,255,.75),inset 0 -3px 8px rgba(0,0,0,.16),0 16px 34px -16px color-mix(in srgb,var(--accent) 75%,transparent),0 3px 6px -2px rgba(0,0,0,.4);transition:transform .22s var(--ease),filter .2s}
.primary::after{content:'';position:absolute;left:8%;right:8%;top:0;height:48%;border-radius:0 0 50% 50%/0 0 100% 100%;background:linear-gradient(180deg,rgba(255,255,255,.45),rgba(255,255,255,0));pointer-events:none}
.primary:active{transform:scale(.97);filter:brightness(1.06)}
.mini-btn,.linkbtn,.wbtn,.close,.chip-btn,.weekday-preset button,.plan-today,.st-chip,.hb-chip{border:0!important;color:var(--fg);background:rgba(255,255,255,.08);-webkit-backdrop-filter:blur(14px);backdrop-filter:blur(14px);
 box-shadow:inset 0 1px 0 rgba(255,255,255,.20),inset 0 0 0 1px rgba(255,255,255,.07),0 8px 18px -12px rgba(0,0,0,.8)}
.mini-btn,.linkbtn,.chip-btn,.weekday-preset button,.st-chip,.hb-chip,.plan-today{border-radius:999px}
.plan-today{display:inline-flex;width:auto;padding:9px 15px;margin:4px 0 16px;color:var(--fg)}
.linkbtn{color:var(--fg);padding:7px 11px 7px 13px;font-size:12px;font-weight:650}
.linkbtn svg{width:14px;height:14px;color:var(--sub)}
.mini-btn.danger,.danger.mini-btn,.op-del{color:#ff8d9b;background:rgba(255,80,105,.12);box-shadow:inset 0 1px 0 rgba(255,255,255,.14),inset 0 0 0 1px rgba(255,90,110,.2)}
.close{border-radius:50%}
.chip-btn{color:var(--sub)}
.chip-btn[aria-pressed="true"],.st-chip[aria-pressed="true"]{background:rgba(255,255,255,.9);color:#111216;box-shadow:inset 0 1px 0 #fff,0 8px 18px -10px rgba(0,0,0,.9)}
/* segmented: a dark well with a raised glass thumb */
.seg{background:rgba(0,0,0,.28);border:0;border-radius:18px;padding:4px;box-shadow:inset 0 2px 6px rgba(0,0,0,.5),inset 0 0 0 1px rgba(255,255,255,.06),0 1px 0 rgba(255,255,255,.05)}
.seg button,.seg label span{border-radius:14px;color:var(--sub)}
.seg button[aria-pressed="true"],.seg input:checked+span{background:linear-gradient(180deg,rgba(255,255,255,.20),rgba(255,255,255,.10));color:var(--fg);box-shadow:inset 0 1px 0 rgba(255,255,255,.35),inset 0 0 0 1px rgba(255,255,255,.08),0 6px 14px -6px rgba(0,0,0,.7)}
/* fields: carved into the glass */
.field input,.field select,.field textarea,.search{border:0!important;background:rgba(0,0,0,.28);border-radius:18px;font-size:15.5px;color:var(--fg);
 box-shadow:inset 0 2px 7px rgba(0,0,0,.5),inset 0 0 0 1px rgba(255,255,255,.07),0 1px 0 rgba(255,255,255,.05);transition:box-shadow .2s var(--ease)}
.field input:focus,.field select:focus,.field textarea:focus{outline:0;box-shadow:inset 0 2px 7px rgba(0,0,0,.5),inset 0 0 0 1.5px var(--accent),0 0 0 4px color-mix(in srgb,var(--accent) 16%,transparent)}
.field>span{color:var(--sub);font-weight:650;font-size:12.5px}
.amount-row input{font-size:28px!important;font-weight:780;letter-spacing:-.8px}
.info-box{border:0;background:rgba(255,255,255,.05);color:var(--sub);border-radius:18px;box-shadow:inset 0 1px 0 rgba(255,255,255,.1),inset 0 0 0 1px rgba(255,255,255,.05)}
.st-sw{border:0;background:rgba(0,0,0,.35);box-shadow:inset 0 2px 5px rgba(0,0,0,.5),inset 0 0 0 1px rgba(255,255,255,.07)}
.st-sw i{background:linear-gradient(180deg,#fff,#d9d9df);box-shadow:0 3px 8px rgba(0,0,0,.5)}
.st-sw-row[aria-checked="true"] .st-sw{background:color-mix(in srgb,var(--accent) 85%,#000);box-shadow:inset 0 1px 0 rgba(255,255,255,.3)}
.st-sw-row[aria-checked="true"] .st-sw i{background:#fff}

/* ---- tab bar: 5 sections, a glass lens slides between them ---- */
.nav{left:14px;right:14px;bottom:calc(12px + env(safe-area-inset-bottom));max-width:520px;padding:6px;border-radius:34px;border:0;background:rgba(40,40,46,.42);
 -webkit-backdrop-filter:blur(30px) saturate(190%);backdrop-filter:blur(30px) saturate(190%);
 box-shadow:inset 0 1px 0 rgba(255,255,255,.26),inset 0 0 0 1px rgba(255,255,255,.08),inset 0 -10px 20px -14px rgba(0,0,0,.6),0 24px 50px -14px rgba(0,0,0,.85)}
.nav-inside{position:relative;display:grid!important;grid-template-columns:repeat(5,minmax(0,1fr))!important;gap:0!important;overflow:visible!important;-webkit-mask-image:none;mask-image:none;padding:0;max-width:none}
.nav-item{position:relative;z-index:1;min-width:0;max-width:none;flex:none;padding:7px 0 6px;gap:3px;border-radius:28px;color:var(--sub);font-size:10.5px;font-weight:620;transition:color .3s var(--ease)}
.nav-item .nav-ico{width:30px;height:26px;background:none!important;border:0!important;box-shadow:none!important;color:inherit!important;transition:transform .35s var(--spring)}
.nav-item[aria-current="page"]{color:var(--fg);font-weight:720}
.nav-item[aria-current="page"] .nav-ico{color:var(--accent)!important;transform:scale(1.08)}
.nav-item:active .nav-ico{transform:scale(.88)}
.nav-ind{position:absolute;left:0;top:0;bottom:0;width:60px;border-radius:28px;z-index:0;pointer-events:none;
 background:linear-gradient(180deg,rgba(255,255,255,.17),rgba(255,255,255,.07));box-shadow:inset 0 1px 0 rgba(255,255,255,.38),inset 0 0 0 1px rgba(255,255,255,.10),inset 0 -6px 12px -8px rgba(0,0,0,.45),0 8px 18px -8px rgba(0,0,0,.7);
 transition:transform .6s var(--spring),width .6s var(--spring),opacity .3s}
/* sub-tabs inside a section */
.subnav{position:relative;display:flex;gap:0;padding:4px;margin:0 0 20px;border-radius:999px;background:rgba(0,0,0,.28);box-shadow:inset 0 2px 6px rgba(0,0,0,.5),inset 0 0 0 1px rgba(255,255,255,.06),0 1px 0 rgba(255,255,255,.05);overflow-x:auto;scrollbar-width:none}
.subnav::-webkit-scrollbar{display:none}
.subnav button{position:relative;z-index:1;flex:1 0 auto;border:0;background:none;color:var(--sub);font-size:13px;font-weight:680;padding:9px 14px;border-radius:999px;white-space:nowrap;transition:color .3s var(--ease)}
.subnav button[aria-selected="true"]{color:var(--fg)}
.subnav-thumb{position:absolute;left:0;top:4px;bottom:4px;width:80px;border-radius:999px;z-index:0;pointer-events:none;
 background:linear-gradient(180deg,rgba(255,255,255,.20),rgba(255,255,255,.09));box-shadow:inset 0 1px 0 rgba(255,255,255,.36),inset 0 0 0 1px rgba(255,255,255,.08),0 6px 14px -6px rgba(0,0,0,.7);
 transition:transform .55s var(--spring),width .55s var(--spring)}

/* ---- sheets, dialogs, toasts ---- */
.overlay{background:rgba(0,0,0,.42);-webkit-backdrop-filter:blur(5px);backdrop-filter:blur(5px)}
.sheet{border:0;border-radius:34px 34px 0 0;background:rgba(26,26,30,.74);-webkit-backdrop-filter:blur(40px) saturate(180%);backdrop-filter:blur(40px) saturate(180%);
 box-shadow:inset 0 1px 0 rgba(255,255,255,.22),inset 0 0 0 1px rgba(255,255,255,.07),0 -30px 80px rgba(0,0,0,.6)}
.hist-tools{background:rgba(26,26,30,.85);-webkit-backdrop-filter:blur(20px);backdrop-filter:blur(20px);border-bottom:0;box-shadow:0 1px 0 rgba(255,255,255,.06)}
.handle{background:rgba(255,255,255,.28);width:40px;height:5px;border-radius:99px}
#modalTitle{font-size:24px;font-weight:800;letter-spacing:-.8px}
.la-card,.toast{background:rgba(30,30,34,.72);-webkit-backdrop-filter:blur(30px) saturate(180%);backdrop-filter:blur(30px) saturate(180%);border:0;
 box-shadow:inset 0 1px 0 rgba(255,255,255,.24),inset 0 0 0 1px rgba(255,255,255,.08),0 26px 60px -18px rgba(0,0,0,.85)}
.la-card{border-radius:30px}
.la-btns button{border-radius:999px;border:0;background:rgba(255,255,255,.1);box-shadow:inset 0 1px 0 rgba(255,255,255,.2)}
.toast{color:var(--fg);border-radius:999px;padding:12px 18px;font-size:13px;font-weight:650;bottom:calc(102px + env(safe-area-inset-bottom))}
.toast.act{display:flex;align-items:center;gap:12px;pointer-events:auto;padding:7px 7px 7px 18px;width:max-content;max-width:calc(100vw - 32px)}
.toast.act span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.toast-act{flex:0 0 auto}
.toast-act{border:0;border-radius:999px;background:rgba(255,255,255,.9);color:#111216;font-weight:760;font-size:12.5px;padding:9px 14px}

/* ---- home ---- */
.hero{border-radius:32px;padding:24px 20px 18px;color:var(--fg);
 background:radial-gradient(90% 80% at 100% 0%,color-mix(in srgb,var(--accent) 16%,transparent),transparent 60%),linear-gradient(160deg,rgba(255,255,255,.12),rgba(255,255,255,.04) 50%,rgba(255,255,255,.07))}
.hero .kicker{color:var(--sub)}
.hero-value{font-size:clamp(40px,12vw,52px);font-weight:820;letter-spacing:-2.4px;color:var(--fg)}
.hero-value small{color:var(--sub);opacity:1}
.hero-sub{color:var(--sub);opacity:1}
.hero .hm{border:0;border-radius:20px;background:rgba(0,0,0,.24);box-shadow:inset 0 2px 7px rgba(0,0,0,.45),inset 0 0 0 1px rgba(255,255,255,.06),0 1px 0 rgba(255,255,255,.06)}
.hero .hm span,.hero .hm small{color:var(--sub)}
.hero .chip{border:0;color:var(--fg);background:rgba(255,255,255,.08);box-shadow:inset 0 1px 0 rgba(255,255,255,.18),inset 0 0 0 1px rgba(255,255,255,.06)}
.quick{gap:8px;margin-top:18px}
.quick-btn{background:none!important;border:0!important;box-shadow:none!important;-webkit-backdrop-filter:none;backdrop-filter:none;padding:4px 0;color:var(--fg);font-size:12.5px;font-weight:650;gap:9px}
.quick-icon{width:62px;height:62px;border-radius:50%;color:var(--fg)!important;background:linear-gradient(160deg,rgba(255,255,255,.16),rgba(255,255,255,.05));-webkit-backdrop-filter:blur(18px);backdrop-filter:blur(18px);
 box-shadow:inset 0 1px 0 rgba(255,255,255,.34),inset 0 0 0 1px rgba(255,255,255,.09),inset 0 -8px 14px -10px rgba(0,0,0,.55),0 14px 26px -14px rgba(0,0,0,.85);transition:transform .25s var(--spring)}
.quick-icon:before{display:none}
.quick-btn:active .quick-icon{transform:scale(.9)}
.quick-icon svg{width:24px;height:24px}

/* ---- rows, icons, progress ---- */
.tint{background:rgba(255,255,255,.06);box-shadow:inset 0 1px 0 rgba(255,255,255,.14),inset 0 0 0 1px rgba(255,255,255,.05)}
.tint:before{opacity:.15}
.op-ico,.cat-ico{border-radius:50%!important;filter:saturate(.85)}
.item,.op,.lim-row+.lim-row,.cat-row+.cat-row,.set-row+.set-row,.st-trow+.st-trow,.rp-row+.rp-row{border-color:rgba(255,255,255,.07)}
.op[open]{background:rgba(255,255,255,.04);border-radius:20px;margin:2px -8px;padding:0 8px}
.op-amt{font-weight:760;letter-spacing:-.3px}
.op-acts{display:flex;justify-content:flex-end;margin-top:12px}
.op-del{display:inline-flex;align-items:center;gap:7px;border:0;border-radius:999px;padding:9px 15px;font-weight:680;font-size:12.5px;transition:transform .18s var(--ease)}
.op-del:active{transform:scale(.95)}
.op-del svg{width:15px;height:15px}
.op-desc{background:rgba(0,0,0,.22);border:0;box-shadow:inset 0 1px 4px rgba(0,0,0,.4);border-radius:16px}
.progress,.lim-bar,.hb-bar,.st-tbar,.plan-progress,.cat-bar,.v76-bars{background:rgba(0,0,0,.30);box-shadow:inset 0 1px 3px rgba(0,0,0,.5)}
.progress>div,.plan-progress i{background:linear-gradient(90deg,color-mix(in srgb,var(--accent) 70%,#fff),var(--accent));box-shadow:0 0 12px -2px color-mix(in srgb,var(--accent) 60%,transparent)}
.currency-badge{border-radius:50%;background:linear-gradient(160deg,rgba(255,255,255,.2),rgba(255,255,255,.06));color:var(--fg);box-shadow:inset 0 1px 0 rgba(255,255,255,.35),inset 0 0 0 1px rgba(255,255,255,.08),0 10px 20px -12px rgba(0,0,0,.8)}
.goal-icon,.daily-entry-icon,.habit-hero-icon,.v6-icon,.lim-cta-ico{border-radius:50%}
.cat-row.v76-tap,.set-row.v76-tap{border-radius:0}
.cat-row.v76-tap:active,.set-row.v76-tap:active{transform:none;background:rgba(255,255,255,.04)}
.cat-chip .cc{border:0;border-radius:22px;background:rgba(255,255,255,.06);box-shadow:inset 0 1px 0 rgba(255,255,255,.14),inset 0 0 0 1px rgba(255,255,255,.06);transition:box-shadow .2s var(--ease),background .2s,transform .2s var(--ease)}
.cat-chip input:checked+.cc{background:rgba(255,255,255,.13);box-shadow:inset 0 1px 0 rgba(255,255,255,.3),inset 0 0 0 1.5px var(--c),0 12px 24px -16px var(--c)}
.cat-chip:active .cc{transform:scale(.96)}
.theme-option{border:0;border-radius:24px;background:rgba(255,255,255,.06);box-shadow:inset 0 1px 0 rgba(255,255,255,.14),inset 0 0 0 1px rgba(255,255,255,.06)}
.theme-option.is-active{box-shadow:inset 0 1px 0 rgba(255,255,255,.3),inset 0 0 0 2px var(--accent),0 14px 30px -16px var(--accent)}
.hb-check{border:0;background:rgba(0,0,0,.25);box-shadow:inset 0 2px 6px rgba(0,0,0,.5),inset 0 0 0 1px rgba(255,255,255,.08)}
.hb-check.on{background:linear-gradient(180deg,color-mix(in srgb,var(--accent) 92%,#fff),color-mix(in srgb,var(--accent) 78%,#000));box-shadow:inset 0 1px 0 rgba(255,255,255,.6),0 10px 22px -10px var(--accent)}
.plan-task{border:0;background:rgba(255,255,255,.05);box-shadow:inset 0 1px 0 rgba(255,255,255,.1),inset 0 0 0 1px rgba(255,255,255,.05);border-radius:22px}
.plan-task-mark{border-radius:50%}
@media (prefers-reduced-motion:reduce){.nav-ind,.subnav-thumb{transition:none}}
'''

JS = open(v79js, encoding='utf-8').read().replace(
    "Object.assign(v8ThemeBg,{aurora:'#060914',base:'#090d0f',yellow:'#0e0b06',mono:'#060606',amethyst:'#0b0711'});",
    "Object.assign(v8ThemeBg,{aurora:'#0b0b0e',base:'#0b0b0e',yellow:'#0b0b0e',mono:'#0b0b0e',amethyst:'#0b0b0e'});")
JS += r'''
/* ---- themes: graphite glass for all, the purple theme is gone ---- */
v8Themes.length=0;[['mono','Графит','Серое жидкое стекло'],['aurora','Лира','Графит и голубой'],['base','Мята','Графит и мята'],['yellow','Янтарь','Графит и янтарь']].forEach(function(t){v8Themes.push(t)});
var v80OldReadState=readState;readState=function(){var r=v80OldReadState();if(!(Number(r.uiVersion)>=8)){r.theme='mono';r.uiVersion=8}if(!v8Themes.some(function(t){return t[0]===r.theme}))r.theme='mono';return r};
/* ---- 5 tabs with sub-tabs inside each section ---- */
var v80Groups=[['home','Обзор','home',['home']],['money','Финансы','wallet',['wallets','limits','goals']],['habits','Привычки','habit',['habits','sleep']],['plan','План','calendar',['plan','routine','daily']],['more','Ещё','settings',['more','notes','screen']]];
var v80Names={wallets:'Кошельки',limits:'Лимиты',goals:'Цели',habits:'Привычки',sleep:'Сон',plan:'План-лист',routine:'Режим',daily:'Дни',more:'Настройки',notes:'Заметки',screen:'Экранное время'};
var v80Last={},v80Thumb={};
function v80Group(p){for(var i=0;i<v80Groups.length;i++)if(v80Groups[i][3].indexOf(p)>=0)return v80Groups[i];return v80Groups[0]}
function v80Slide(el,key,store,x,w){if(store[key]&&(store[key][0]!==x||store[key][1]!==w)){el.style.transition='none';el.style.transform='translateX('+store[key][0]+'px)';el.style.width=store[key][1]+'px';void el.offsetWidth;el.style.transition=''}el.style.transform='translateX('+x+'px)';el.style.width=w+'px';store[key]=[x,w]}
renderNav=function(){var bar=$('navigation');if(!bar)return;var g=v80Group(page);v80Last[g[0]]=page;
 bar.innerHTML='<i class="nav-ind" aria-hidden="true"></i>'+v80Groups.map(function(x){var target=v80Last[x[0]]||x[3][0];return '<button type="button" class="nav-item" data-page="'+target+'" aria-current="'+(x===g?'page':'false')+'"><span class="nav-ico">'+ico(x[2])+'</span><span>'+x[1]+'</span></button>'}).join('');
 var cur=bar.querySelector('[aria-current="page"]'),ind=bar.querySelector('.nav-ind');if(cur)v80Slide(ind,'nav',v80Thumb,cur.offsetLeft,cur.offsetWidth)};
var v80OldRender=render;render=function(){v80OldRender();var g=v80Group(page),sec=$('content')&&$('content').firstElementChild;if(!sec||g[3].length<2||g[3].indexOf(page)<0)return;
 var html='<div class="subnav" role="tablist" aria-label="'+h(g[1])+'"><i class="subnav-thumb" aria-hidden="true"></i>'+g[3].map(function(p){return '<button type="button" role="tab" data-page="'+p+'" aria-selected="'+(p===page)+'">'+h(v80Names[p]||p)+'</button>'}).join('')+'</div>';
 var back=sec.querySelector(':scope > .st-back');if(back)back.insertAdjacentHTML('afterend',html);else sec.insertAdjacentHTML('afterbegin',html);
 var nav=sec.querySelector('.subnav'),on=nav.querySelector('[aria-selected="true"]');if(on){v80Slide(nav.querySelector('.subnav-thumb'),g[0],v80Thumb,on.offsetLeft,on.offsetWidth);var l=on.offsetLeft-nav.clientWidth/2+on.offsetWidth/2;nav.scrollLeft=Math.max(0,l)}};
window.addEventListener('resize',function(){if(S)renderNav()});
'''
# the 7.6 nav indicator from 7.6-pre is replaced by the 5-tab bar above
start = JS.index('// nav: a highlight that slides')
end = JS.index("window.addEventListener('scroll'")
JS = JS[:start] + JS[end:]

once('<style>', '<style>\n' + FONT)
once('</style>\n</head>', CSS + '</style>\n</head>')
once('\ninit();\n})();', '\n' + JS + '\ninit();\n})();')
open(dst, 'w', encoding='utf-8').write(s)
print('ok', len(s))
