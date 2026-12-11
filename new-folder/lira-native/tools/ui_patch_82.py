# Lira 7.7.0 — launch animation and speed-ups without touching the design.
#  * launch: a graphite curtain with the «Лира.» wordmark (soft halo, glare across the letters) that
#    flies into its place in the header while the whole app rises into view in one motion; charts
#    grow once visible. Replaces the old start where parts of the interface popped in one by one.
#  * speed: time-zone and number formatting reuse their Intl formatters (results proven identical),
#    and in-page glass is drawn without the per-frame live blur (pixel-checked on every screen).
# usage: python3 ui_patch_82.py app81.html app82.html
import sys
src, dst = sys.argv[1:3]
s = open(src, encoding='utf-8').read()


def once(old, new):
    global s
    assert s.count(old) == 1, (old[:70], s.count(old))
    s = s.replace(old, new)


PERF_JS = r'''/* ---- 7.7 speed: same results, far fewer Intl calls ---- */
/* time zone names are checked once each instead of building a formatter on every date */
var v82TzOk={},v82OldValidTz=v6ValidTimezone;
v6ValidTimezone=function(s){var k=typeof s+':'+s;if(!Object.prototype.hasOwnProperty.call(v82TzOk,k))v82TzOk[k]=v82OldValidTz(s);return v82TzOk[k]};
/* the phone's own zone is re-read at most every 2 s (it can change while travelling) */
var v82SysTz=null,v82SysAt=0;
v6Zone=function(){var z=S&&S.timezone;if(z&&v6ValidTimezone(z))return z;var now=Date.now();
 if(v82SysTz===null||now-v82SysAt>2000||now<v82SysAt){try{v82SysTz=Intl.DateTimeFormat().resolvedOptions().timeZone||''}catch(e){v82SysTz=false}v82SysAt=now}
 return v82SysTz===false?z:(v82SysTz||z)};
/* wall-clock parts: the zone offset is looked up once per UTC day; days with a clock change use the exact path */
function v82RawParts(ts,id){if(!v6TzFormatter||v6TzFormatterId!==id){v6TzFormatter=new Intl.DateTimeFormat('en-GB',{timeZone:id,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'});v6TzFormatterId=id}
 var items=v6TzFormatter.formatToParts(new Date(ts)),res={};items.forEach(function(x){if(x.type!=='literal')res[x.type]=Number(x.value)});return res}
function v82Offset(ms,id){var p=v82RawParts(ms,id);return Date.UTC(p.year,p.month-1,p.day,p.hour,p.minute,p.second)-ms}
var v82Off={},v82OffZone=null;
v6Parts=function(ts){var id=v6Zone(),ms=new Date(ts).getTime();if(!isFinite(ms))return v82RawParts(ts,id);
 if(v82OffZone!==id){v82Off={};v82OffZone=id}
 var day=Math.floor(ms/864e5),o=v82Off[day];
 if(o===undefined){var a=v82Offset(day*864e5,id),b=v82Offset(day*864e5+86399000,id);o=v82Off[day]=(a===b&&isFinite(a)&&a%1000===0)?a:null}
 if(o===null)return v82RawParts(ts,id);
 var w=new Date(ms+o);if(w.getUTCFullYear()<1000)return v82RawParts(ts,id);
 return {day:w.getUTCDate(),month:w.getUTCMonth()+1,year:w.getUTCFullYear(),hour:w.getUTCHours(),minute:w.getUTCMinutes(),second:w.getUTCSeconds()}};
/* amounts: one number formatter per precision instead of a new one for every amount on screen */
var v82NumFmt={};
money=function(n,max){n=Number(n)||0;var digits=max==null?2:Math.max(0,Math.min(6,max)),lo=Math.min(2,digits),k=lo+'|'+digits;
 var f=v82NumFmt[k];if(!f)f=v82NumFmt[k]=new Intl.NumberFormat('ru-RU',{minimumFractionDigits:lo,maximumFractionDigits:digits});return f.format(n)};
'''

PERF_CSS = r'''/* ---- 7.7 speed: glass inside the page without the costly live blur ----
   Under in-page cards there is only the smooth graphite background, so blurring it every frame
   changes nothing you can see while costing the GPU on each scrolled frame. The colour step
   (saturate) and the glass-on-glass layering stay, so cards and their buttons look the same
   (checked pixel by pixel on every screen). Overlays — the strip, the header on scroll, sheets,
   dialogs, toasts, the history toolbar — keep their real blur. */
:is(.glass,.hero):not(.hist-tools *){-webkit-backdrop-filter:saturate(1.7)!important;backdrop-filter:saturate(1.7)!important}
:is(.chip-btn,.hb-chip,.linkbtn,.mini-btn,.plan-today,.quick-icon,.st-chip,.wbtn,.weekday-preset button):not(.hist-tools *){-webkit-backdrop-filter:brightness(1)!important;backdrop-filter:brightness(1)!important}
/* this one sits right under the bright "Добавить дело" button and picks up its glow through the blur */
#content .plan-buttons .mini-btn{-webkit-backdrop-filter:blur(14px)!important;backdrop-filter:blur(14px)!important}
'''

INTRO_CSS = r'''/* ======================= Lira 7.7 · launch ======================= */
#lira-intro{position:fixed;inset:0;z-index:2147483000;display:grid;place-items:center;pointer-events:auto;overflow:hidden;animation:liSafety .35s ease 4.5s forwards}
#lira-intro .li-bg{position:absolute;inset:0;background:#0b0b0e}
#lira-intro .li-bg::before{content:'';position:absolute;inset:0;background:radial-gradient(60% 34% at 12% 4%,rgba(255,255,255,.07),transparent 70%),radial-gradient(56% 36% at 96% 96%,rgba(210,215,230,.06),transparent 72%),linear-gradient(180deg,#141418,#0b0b0e 55%,#09090c)}
#lira-intro .li-halo{position:absolute;left:50%;top:46%;width:min(118vw,560px);aspect-ratio:1;border-radius:50%;transform:translate(-50%,-50%) scale(.55);opacity:0;
 background:radial-gradient(closest-side,rgba(255,255,255,.13),rgba(214,218,232,.06) 42%,rgba(214,218,232,.02) 62%,transparent 74%)}
#lira-intro .li-word{position:relative;margin-top:-8vh;opacity:0;font-family:Onest,Roboto,-apple-system,sans-serif;font-size:58px;font-weight:800;letter-spacing:-.0417em;line-height:normal;white-space:nowrap}
#lira-intro .li-w{display:inline-block;transform-origin:0 0;will-change:transform;
 background:linear-gradient(110deg,rgba(255,255,255,0) 40%,rgba(255,255,255,.95) 50%,rgba(255,255,255,0) 60%) no-repeat,linear-gradient(180deg,#fff 20%,#b9bac3);
 background-size:280% 100%,100% 100%;background-position:135% 0,0 0;-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent}
#lira-intro .li-w>span{-webkit-text-fill-color:var(--accent)}
html.li-in #lira-intro .li-word{animation:liWordIn .66s cubic-bezier(.2,.9,.25,1) both}
html.li-in #lira-intro .li-w{animation:liShine 1.15s cubic-bezier(.45,0,.25,1) .16s both}
html.li-in #lira-intro .li-halo{animation:liHalo 1s cubic-bezier(.2,.8,.2,1) both}
/* reveal: the word flies into the header (script), the curtain lifts and the app rises as one piece */
html.li-reveal #lira-intro .li-bg{animation:liBgOut .72s cubic-bezier(.4,0,.2,1) .08s both}
html.li-reveal #lira-intro .li-halo{animation:liHaloOut .8s cubic-bezier(.2,.7,.2,1) both}
html.li-reveal #content{animation:liRise .86s cubic-bezier(.16,.84,.24,1) .1s both}
html.li-reveal .topbar .top-mini{animation:liDrop .62s cubic-bezier(.2,.8,.2,1) .34s both}
html.li-reveal .nav{animation:liDock .84s cubic-bezier(.16,.9,.24,1) .18s both}
html.li-fly .topbar .brand>span:last-child{opacity:0}
html.li-land .topbar .brand>span:last-child{transition:opacity .16s ease}
/* charts wait under the curtain and grow once the app is in view */
html.li-wait #content *{animation-play-state:paused!important}
@keyframes liWordIn{0%{opacity:0;transform:translateY(16px) scale(.9);filter:blur(12px)}55%{filter:blur(0)}100%{opacity:1;transform:none;filter:blur(0)}}
@keyframes liShine{from{background-position:135% 0,0 0}to{background-position:-35% 0,0 0}}
@keyframes liHalo{from{opacity:0;transform:translate(-50%,-50%) scale(.55)}to{opacity:1;transform:translate(-50%,-50%) scale(1)}}
@keyframes liHaloOut{from{opacity:1;transform:translate(-50%,-50%) scale(1)}to{opacity:0;transform:translate(-50%,-50%) scale(1.7)}}
@keyframes liBgOut{to{opacity:0}}
@keyframes liRise{from{opacity:0;transform:translateY(34px) scale(.965)}to{opacity:1;transform:none}}
@keyframes liDrop{from{opacity:0;transform:translateY(-8px)}to{opacity:1;transform:none}}
@keyframes liDock{from{opacity:0;transform:translateY(calc(100% + 28px)) scale(.96)}to{opacity:1;transform:none}}
@keyframes liSafety{to{opacity:0;visibility:hidden;pointer-events:none}}
@media (prefers-reduced-motion:reduce){html.li-in #lira-intro .li-word{animation:none;opacity:1}html.li-in #lira-intro .li-w,html.li-in #lira-intro .li-halo{animation:none}
 html.li-reveal #content,html.li-reveal .nav,html.li-reveal .topbar .top-mini,html.li-reveal #lira-intro .li-halo{animation:none}}
'''

INTRO_HTML = r'''<div id="lira-intro" aria-hidden="true"><div class="li-bg"><i class="li-halo"></i></div><div class="li-word"><span class="li-w">Лира<span>.</span></span></div></div>
'''

INTRO_JS = r'''<script>
/* Lira 7.7 — launch: one coordinated entrance instead of the app appearing piece by piece.
   Runs after the app script; if anything fails the curtain still lifts (and CSS lifts it after 4.5 s). */
(function(){var d=document,root=d.documentElement,intro=d.getElementById('lira-intro');if(!intro)return;
 var reduce=false;try{reduce=!!(window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches)}catch(e){}
 var raf=window.requestAnimationFrame||function(f){return setTimeout(function(){f(Date.now())},16)};
 function wait(p,ms){return new Promise(function(res){var t=setTimeout(res,ms);Promise.resolve(p).then(function(){clearTimeout(t);res()},function(){clearTimeout(t);res()})})}
 function fontsReady(){try{return d.fonts&&d.fonts.load?Promise.all([d.fonts.load('800 58px Onest','Лира.'),d.fonts.ready]):null}catch(e){return null}}
 function finish(){root.classList.remove('li-wait','li-in','li-reveal','li-fly','li-land');if(intro&&intro.parentNode)intro.parentNode.removeChild(intro);intro=null}
 var shownAt=0,started=false;
 function reveal(){if(started||!intro)return;started=true;intro.style.pointerEvents='none';
  if(reduce){root.classList.remove('li-wait');intro.style.transition='opacity .22s ease';intro.style.opacity='0';setTimeout(finish,260);return}
  var w=intro.querySelector('.li-w'),t=d.querySelector('.topbar .brand>span:last-child'),flew=false;
  root.classList.remove('li-wait');root.classList.add('li-reveal');
  try{if(w&&t&&w.animate){var a=w.getBoundingClientRect(),b=t.getBoundingClientRect();
   if(a.width>0&&b.width>0&&b.bottom>0&&b.top<innerHeight){var s=b.width/a.width,dx=b.left-a.left,dy=b.top-a.top;root.classList.add('li-fly');flew=true;
    w.animate([{transform:'translate(0,0) scale(1)'},{transform:'translate('+dx+'px,'+dy+'px) scale('+s+')'}],{duration:780,easing:'cubic-bezier(.66,0,.18,1)',fill:'forwards'});
    setTimeout(function(){root.classList.add('li-land');root.classList.remove('li-fly');if(w.animate)w.animate([{opacity:1},{opacity:0}],{duration:160,fill:'forwards'})},700)}}}catch(e){}
  if(!flew&&w&&w.animate){try{w.animate([{opacity:1,transform:'none'},{opacity:0,transform:'scale(.96)'}],{duration:320,fill:'forwards'})}catch(e){}}
  setTimeout(finish,1120)}
 root.classList.add('li-wait');
 wait(fontsReady(),350).then(function(){raf(function(){shownAt=Date.now();root.classList.add('li-in');
  wait(fontsReady(),900).then(function(){var left=560-(Date.now()-shownAt);setTimeout(function(){raf(reveal)},Math.max(0,left))})})});
 setTimeout(function(){if(!started)reveal()},3200);
})();
</script>
'''

once("v8Version='7.6.1'", "v8Version='7.7.0'")
once('</style>\n</head>', PERF_CSS + INTRO_CSS + '</style>\n</head>')
once('<body>\n', '<body>\n' + INTRO_HTML)
once('\ninit();\n})();', '\n' + PERF_JS + '\ninit();\n})();')
once('</script>\n</body>', '</script>\n' + INTRO_JS + '</body>')
open(dst, 'w', encoding='utf-8').write(s)
print('ok', len(s))
