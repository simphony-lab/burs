# Lira 7.8.0 — smoothness, and Lira's own keyboard next to the system one.
#  * speed: no live backdrop blur anywhere (it cost the phone's GPU a full extra pass per card, button,
#    sheet and header on every frame); the glass is painted into plain colours instead. Sheets slide as
#    one layer, closing no longer copies the whole sheet, long lists lay out only what is on screen,
#    reminders go to Android in one call instead of an iframe every 85 ms, island settings are sent
#    after the frame is drawn, the bottom strip is updated instead of rebuilt.
#  * keyboard: the system keyboard opens as before; a small button on the right switches to Lira's own.
# usage: python3 ui_patch_83.py app82.html app83.html
import re
import sys
src, dst = sys.argv[1:3]
s = open(src, encoding='utf-8').read()


def once(old, new):
    global s
    assert s.count(old) == 1, (old[:70], s.count(old))
    s = s.replace(old, new)


# ---------------------------------------------------------------- CSS
head, rest = s.split('</style>\n</head>', 1)
a = head.index('/* ---- 7.7 speed: glass inside the page')
b = head.index('/* ======================= Lira 7.7 · launch')
head = head[:a] + head[b:]
head, n = re.subn(r'(?:-webkit-)?backdrop-filter:[^;}]*;?', '', head)
print('backdrop-filter declarations removed:', n)
assert 'backdrop-filter' not in head

PERF_CSS = r'''/* ======================= Lira 7.8 · smoothness =======================
   No backdrop-filter anywhere: every one is a separate pass for the phone's GPU, on every frame.
   What the blur used to show is painted here as plain colours. */
html{touch-action:manipulation}
:root,:root[data-theme]{--navbg:rgb(27,27,31);--lift:rgba(255,255,255,.055)}
/* buttons on glass were lit twice (glass behind them + their own); keep that light as a flat layer */
:is(.glass,.hero) :is(.mini-btn,.linkbtn,.wbtn,.chip-btn,.st-chip,.hb-chip,.weekday-preset button){background-image:linear-gradient(var(--lift),var(--lift))}
/* the card's rim and shade without a mask layer and without 32-60 px blurs: same light, a fraction of the drawing */
.glass,.hero{box-shadow:inset 0 1px 0 rgba(255,255,255,.12),0 5px 10px -4px rgba(0,0,0,.5)}
.glass .glass{box-shadow:inset 0 1px 0 rgba(255,255,255,.08),0 6px 12px -8px rgba(0,0,0,.6)}
.glass::after,.hero::after{padding:0;background:none;-webkit-mask:none;mask:none;border:1px solid;border-color:rgba(255,255,255,.25) rgba(255,255,255,.06) rgba(255,255,255,.09) rgba(255,255,255,.2)}
.glass::before,.hero::before{background:radial-gradient(110% 60% at 12% -8%,rgba(255,255,255,.13),transparent 55%),linear-gradient(180deg,transparent 55%,rgba(0,0,0,.24))}
.mini-btn,.linkbtn,.wbtn,.close,.chip-btn,.weekday-preset button,.plan-today,.st-chip,.hb-chip{box-shadow:inset 0 1px 0 rgba(255,255,255,.20),inset 0 0 0 1px rgba(255,255,255,.07),0 3px 6px -3px rgba(0,0,0,.6)}
.mini-btn.danger,.danger.mini-btn,.op-del{box-shadow:inset 0 1px 0 rgba(255,255,255,.14),inset 0 0 0 1px rgba(255,90,110,.2)}
.chip-btn[aria-pressed="true"],.st-chip[aria-pressed="true"]{background-image:none!important;box-shadow:0 3px 8px -4px rgba(0,0,0,.8)}
.topbar.scrolled{background:#17171b}
.overlay{background:none}
.overlay::before{content:'';position:absolute;inset:0;background:rgba(0,0,0,.6);pointer-events:none}
.sheet{position:relative;background:#17171b}
.hist-tools{background:#1a1a1e}
.la-over{background:rgba(2,4,10,.68)}
.la-card,.toast{background:#1e1e22}
.hb-cele{background:radial-gradient(circle at 50% 40%,color-mix(in srgb,var(--cb,#fff) 26%,rgba(3,5,10,.96)),rgba(3,5,10,.975) 60%)}
/* the strip fades at its ends with two painted edges instead of a mask over the scroller */
.nav-inside{-webkit-mask-image:none;mask-image:none}
.nav::before,.nav::after{content:'';position:absolute;top:5px;bottom:5px;width:16px;z-index:1;pointer-events:none;border-radius:19px 0 0 19px;left:4px;background:linear-gradient(90deg,rgb(27,27,31) 25%,rgba(27,27,31,0))}
.nav::after{left:auto;right:4px;border-radius:0 19px 19px 0;background:linear-gradient(270deg,rgb(27,27,31) 25%,rgba(27,27,31,0))}
/* sections: only what is on screen moves, as a few layers, and it lands sooner */
.page.enter>*{animation:none}
.page.enter>*:nth-child(-n+7){animation:v83Up .4s cubic-bezier(.22,.8,.24,1) both}
.page.enter>*:nth-child(n+2){animation-delay:.02s}.page.enter>*:nth-child(n+3){animation-delay:.04s}.page.enter>*:nth-child(n+4){animation-delay:.06s}
.page.enter>*:nth-child(n+5){animation-delay:.08s}.page.enter>*:nth-child(n+6){animation-delay:.1s}
@keyframes v83Up{from{opacity:0;transform:translate3d(var(--dx),8px,0)}to{opacity:1;transform:none}}
/* sheets: the dim and the sheet are two separate layers; the sheet only slides */
.overlay.open{animation:none}
.overlay.open::before{animation:v75Fade .26s ease both}
.overlay.open .sheet{animation:v83SheetIn .44s cubic-bezier(.3,.76,.12,1) both}
@keyframes v83SheetIn{from{transform:translate3d(0,100%,0)}to{transform:none}}
.overlay.closing{display:flex;pointer-events:none}
.overlay.closing::before{animation:v75FadeOut .26s ease both}
.overlay.closing .sheet{animation:v83SheetOut .26s cubic-bezier(.4,0,.9,.6) both}
@keyframes v83SheetOut{to{transform:translate3d(0,100%,0)}}
/* long lists: rows off screen are not laid out or painted until they come near */
#v8HistList .op-day,#v76CatList .op-day{content-visibility:auto;contain-intrinsic-size:auto 260px}
.st-pick .st-app,.pick-grid .pick{content-visibility:auto;contain-intrinsic-size:auto 54px}
/* endless animations: emblems glint a few times and rest; previews stop when they are off screen */
.hb-emb.b2 .hb-shine,.hb-emb.b3 .hb-shine{animation-iteration-count:2}
.hb-emb.b3 .hb-orbit{animation-iteration-count:1}
.hb-cele-card .hb-emb .hb-shine,.hb-cele-card .hb-emb .hb-orbit{animation-iteration-count:infinite}
.ip-phone,.st-preview{contain:content}
.v83-rest,.v83-rest *{animation-play-state:paused!important}
@media (prefers-reduced-motion:reduce){.page.enter>*,.page.enter>*:nth-child(-n+7),.overlay.open::before,.overlay.open .sheet{animation:none!important}.overlay.closing{display:none}}
'''

s = head + PERF_CSS + '/*KB_CSS*/' + '</style>\n</head>' + rest

# ---------------------------------------------------------------- JS: sheets
once("function openModal(title,html,onSubmit){modal=", "function openModal(title,html,onSubmit){sheetStay();modal=")
# a sheet used to open scrolled to where the previous one was left
once("$('modalBody').innerHTML=html;$('overlay').classList.add('open');document.body.style.overflow='hidden';",
     "$('modalBody').innerHTML=html;var fresh=!$('overlay').classList.contains('open')||sheetTitle!==title;sheetTitle=title;$('overlay').classList.add('open');if(fresh)$('overlay').querySelector('.sheet').scrollTop=0;document.body.style.overflow='hidden';")
once("function openModal(title,html,onSubmit){sheetStay();", "var sheetTitle='';\nfunction openModal(title,html,onSubmit){sheetStay();")
once("$('overlay').classList.remove('open');$('modalBody').innerHTML='';document.body.style.overflow='';setTimeout(checkDayReviewPrompt,300)}",
     "sheetAway();document.body.style.overflow='';setTimeout(checkDayReviewPrompt,300)}\n"
     "// The sheet itself slides away (its ids are dropped at once, so for the code it is already empty).\n"
     "var sheetTimer=0;\n"
     "function sheetStay(){clearTimeout(sheetTimer);sheetTimer=0;$('overlay').classList.remove('closing')}\n"
     "function sheetAway(){var ov=$('overlay'),body=$('modalBody'),was=ov.classList.contains('open');ov.classList.remove('open');\n"
     " if(!was||v75Reduce()){sheetStay();body.innerHTML='';return}\n"
     " Array.prototype.forEach.call(body.querySelectorAll('[id]'),function(e){e.removeAttribute('id')});\n"
     " Array.prototype.forEach.call(body.querySelectorAll('input,textarea,select,button'),function(e){e.tabIndex=-1});\n"
     " if(document.activeElement&&body.contains(document.activeElement))document.activeElement.blur();\n"
     " ov.classList.add('closing');clearTimeout(sheetTimer);sheetTimer=setTimeout(function(){sheetTimer=0;ov.classList.remove('closing');if(!ov.classList.contains('open'))body.innerHTML=''},270)}")
i = s.index("var v75OldClose=closeModal;closeModal=function(){")
j = s.index(" v75OldClose()};\n", i) + len(" v75OldClose()};\n")
s = s[:i] + s[j:]

PERF_JS = r'''/* ---- 7.8 speed ---- */
var LN=window.LiraN||null; // Android side of 7.8 (only in the app)
/* reminders: one call to Android for the whole list instead of an iframe every 85 ms */
var v83Cmd=[],v83CmdT=0,v83OldQueue=nativeQueue;
nativeQueue=function(cmd){if(!LN||typeof LN.alarms!=='function'){v83OldQueue(cmd);return}
 v83Cmd.push(cmd);if(!v83CmdT)v83CmdT=setTimeout(function(){v83CmdT=0;var list=v83Cmd;v83Cmd=[];var ok=false;try{ok=LN.alarms(JSON.stringify(list))!==false}catch(e){}if(!ok)list.forEach(function(c){v83OldQueue(c)})},0)};
/* island settings: worked out and sent once the frame is on screen, and at once when Lira is hidden */
var v83OldPush=stPush,v83PushT=0,v83PushForce=false;
function v83PushNow(){clearTimeout(v83PushT);v83PushT=0;var f=v83PushForce;v83PushForce=false;v83OldPush(f)}
stPush=function(force){if(!ST||!S)return;if(force)v83PushForce=true;if(!v83PushT)v83PushT=setTimeout(function(){v83PushT=0;
  if(window.requestIdleCallback)requestIdleCallback(v83PushNow,{timeout:500});else v83PushNow()},420)};
document.addEventListener('visibilitychange',function(){if(document.hidden&&S)v83PushNow()});
window.addEventListener('pagehide',function(){if(S)v83PushNow()});
/* bottom strip: built once; after that only the current section changes */
var v83OldNav=renderNav,v83NavPage=null,v83NavRaf=0;
function v83NavCenter(smooth){var nav=$('navigation'),c=nav&&nav.querySelector('[aria-current="page"]');if(!c||!nav.clientWidth)return;
 var x=Math.max(0,Math.min(nav.scrollWidth-nav.clientWidth,c.offsetLeft-nav.offsetLeft-nav.clientWidth/2+c.offsetWidth/2));if(c.offsetParent!==nav.offsetParent)x=c.offsetLeft-nav.clientWidth/2+c.offsetWidth/2;
 if(Math.abs(nav.scrollLeft-x)<1)return;try{nav.scrollTo({left:x,behavior:smooth&&!v75Reduce()?'smooth':'auto'})}catch(e){nav.scrollLeft=x}}
renderNav=function(){var nav=$('navigation');if(!nav)return;var built=nav.dataset.v83&&nav.children.length>1;
 if(!built){v83OldNav();nav.dataset.v83='1';v83NavPage=page;v75LastNav=page;return}
 if(v83NavPage===page)return;v83NavPage=page;v75LastNav=page;
 var cur=page==='screen'?'more':page;Array.prototype.forEach.call(nav.children,function(b){var on=b.dataset.page===cur;b.setAttribute('aria-current',on?'page':'false');b.classList.toggle('pop',on)});
 cancelAnimationFrame(v83NavRaf);v83NavRaf=requestAnimationFrame(function(){v83NavCenter(true)})};
/* previews with endless animations rest while they are off screen */
var v83Io=window.IntersectionObserver?new IntersectionObserver(function(list){list.forEach(function(x){x.target.classList.toggle('v83-rest',!x.isIntersecting)})}):null;
v75After.push(v83Rest);
function v83Rest(){if(!v83Io)return;v83Io.disconnect();Array.prototype.forEach.call(document.querySelectorAll('.ip-phone,.st-preview'),function(e){v83Io.observe(e)})}
var v83OldRender=render;render=function(){v83OldRender();if(page==='screen')v83Rest()};
/* app icons: decoded two per frame, so long lists stay smooth while they fill */
stFillIcons=function(root){var list=Array.prototype.slice.call((root||document).querySelectorAll('[data-st-icon]'));
 (function step(){list.splice(0,2).forEach(function(el){if(!el.isConnected)return;var url=stIconUrl(el.dataset.stIcon);if(url){var img=document.createElement('img');img.className=el.className;img.decoding='async';img.src=url;img.alt='';el.replaceWith(img)}else el.removeAttribute('data-st-icon')});if(list.length)requestAnimationFrame(step)})()};
/* header: told by the browser when the page leaves the top, no work on every scrolled frame */
'''

once("window.addEventListener('scroll',function(){var t=document.querySelector('.topbar');if(t)t.classList.toggle('scrolled',window.scrollY>6)},{passive:true});",
     "var v79Scrolled=false;window.addEventListener('scroll',function(){var on=window.scrollY>6;if(on===v79Scrolled)return;v79Scrolled=on;var t=document.querySelector('.topbar');if(t)t.classList.toggle('scrolled',on)},{passive:true});")
PERF_JS = PERF_JS.replace("/* header: told by the browser when the page leaves the top, no work on every scrolled frame */\n", '')
# ---------------------------------------------------------------- Lira keyboard
KB_CSS = r'''/* ---- Lira keyboard: the small switch on the right, above the system keyboard ---- */
.kb-btn{position:fixed;right:8px;bottom:8px;z-index:95;display:none;align-items:center;gap:7px;height:34px;padding:0 13px 0 11px;border:0;border-radius:99px;background:#2b2b31;color:var(--fg);
 font-size:12.5px;font-weight:700;letter-spacing:-.1px;box-shadow:inset 0 0 0 1px rgba(255,255,255,.12),0 4px 12px rgba(0,0,0,.5);-webkit-user-select:none;user-select:none}
.kb-btn svg{width:19px;height:19px;color:var(--sub)}
.kb-btn:active{background:#43434b}
.kb-btn.on{display:flex}
/* while a keyboard is up the bottom strip steps aside, and fields stop short of the switch */
html.kb-up .nav,html.kb-up body::after{visibility:hidden}
html.kb-up :is(input,textarea){scroll-margin-block:70px 56px}
html.kb-up .sheet{padding-bottom:58px}
'''
KB_JS = r'''/* ---- 7.8 Lira keyboard ----
   The system keyboard opens as always. While it is up, a small button on the right switches to Lira's own
   keyboard (drawn by the Android side, window.LiraN); it stays while you move between fields and the next
   time you open a field the system one is back. Lira's keyboard types straight into the page. */
var kbOn=false,kbEl=null,kbIme=false,kbBtn=null,kbCapsSent=null,kbSpaceAt=0,kbOutT=0;
function kbHas(){return !!(LN&&typeof LN.kb==='function')}
function kbSend(o){try{return LN.kb(JSON.stringify(o))!==false}catch(e){return false}}
function kbKind(el){if(!el||el.nodeType!==1||el.disabled||el.readOnly)return '';if(el.isContentEditable)return 'rich';if(el.tagName==='TEXTAREA')return 'area';
 return el.tagName==='INPUT'&&/^(text|search|tel|url|email|password|number)$/.test(el.type)?'line':''}
function kbMode(el){return el.dataset.kbIm!==undefined?el.dataset.kbIm:(el.getAttribute('inputmode')||'')}
function kbNum(el){return kbKind(el)==='line'&&(/^(decimal|numeric|tel)$/.test(kbMode(el))||el.type==='number'||el.type==='tel')}
function kbNext(el){var f=el.form;if(!f)return null;var list=Array.prototype.filter.call(f.elements,function(x){return kbKind(x)&&x.tabIndex>=0&&x.offsetParent});var i=list.indexOf(el);return i>=0&&i<list.length-1?list[i+1]:null}
function kbEnterKind(el){return kbKind(el)!=='line'?'nl':kbNext(el)?'next':'done'}
function kbBefore(el){if(kbKind(el)==='rich'){var s=getSelection();if(!s||!s.rangeCount)return '';var n=s.focusNode,o=s.focusOffset;if(!n)return '';return n.nodeType===3?n.data.slice(0,o):''}
 try{return el.selectionStart===null?null:el.value.slice(0,el.selectionStart)}catch(e){return null}}
function kbCaps(){var el=kbEl;if(!el||kbNum(el)||/^(url|email|password)$/.test(el.type||''))return false;var b=kbBefore(el);return b!==null&&(/^\s*$/.test(b)||/[.!?…]["»”)]?\s+$/.test(b)||/\n\s*$/.test(b))}
function kbNone(el){if(el.dataset.kbIm===undefined){el.dataset.kbIm=el.getAttribute('inputmode')||'';el.setAttribute('inputmode','none')}}
function kbBack(el){if(!el||el.dataset.kbIm===undefined)return;var m=el.dataset.kbIm;delete el.dataset.kbIm;if(m)el.setAttribute('inputmode',m);else el.removeAttribute('inputmode')}
function kbDraw(){document.documentElement.classList.toggle('kb-up',kbOn||(kbIme&&!!kbEl));
 if(!kbBtn){if(!kbHas()||!kbIme)return;kbBtn=document.createElement('button');kbBtn.type='button';kbBtn.className='kb-btn';kbBtn.tabIndex=-1;kbBtn.setAttribute('aria-label','Включить клавиатуру Лиры');
  kbBtn.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2.5" y="6" width="19" height="12.5" rx="2.5"/><path d="M6.5 10h.01M10.2 10h.01M13.8 10h.01M17.5 10h.01M8 14.5h8"/></svg><span>Лира</span>';
  // the field must keep its focus (and the caret) while the button is pressed
  kbBtn.addEventListener('pointerdown',function(e){e.preventDefault()});kbBtn.addEventListener('mousedown',function(e){e.preventDefault()});
  kbBtn.addEventListener('click',function(e){e.preventDefault();e.stopPropagation();kbStart()});document.body.appendChild(kbBtn)}
 kbBtn.classList.toggle('on',kbIme&&!kbOn&&!!kbEl)}
function kbShowFor(el){var n=kbNum(el),part=el.dataset.part;kbCapsSent=kbCaps();
 return kbSend({op:'show',mode:n?'num':'text',dot:part==='date'?'.':part==='time'?':':',',enter:kbEnterKind(el),caps:kbCapsSent})}
function kbStart(){var el=kbEl;if(kbOn||!el||!el.isConnected||!kbHas())return;kbNone(el);if(kbShowFor(el)){kbOn=true;kbSee()}else kbBack(el);kbDraw()}
/* ime: hand the place back to the system keyboard */
function kbStop(ime){if(!kbOn)return;kbOn=false;kbBack(kbEl);kbSend({op:'hide',ime:!!ime});kbDraw()}
function kbSee(){var el=kbEl;setTimeout(function(){if(el&&el===kbEl&&el.isConnected&&kbKind(el)!=='rich'){var r=el.getBoundingClientRect();if(r.top<64||r.bottom>innerHeight-50)el.scrollIntoView({block:'nearest',behavior:v75Reduce()?'auto':'smooth'})}},230)}
document.addEventListener('focusin',function(e){if(!kbHas())return;var el=e.target;clearTimeout(kbOutT);if(!kbKind(el)){if(kbOn)kbStop(false);kbEl=null;kbDraw();return}
 if(kbEl&&kbEl!==el)kbBack(kbEl);kbEl=el;if(kbOn){kbNone(el);kbShowFor(el);kbSee()}kbDraw()});
document.addEventListener('focusout',function(e){if(!kbHas()||e.target!==kbEl)return;var el=kbEl;clearTimeout(kbOutT);
 kbOutT=setTimeout(function(){if(document.activeElement===el&&el.isConnected)return;kbBack(el);if(kbEl===el){if(kbOn)kbStop(false);kbEl=null}kbDraw()},60)});
document.addEventListener('selectionchange',function(){if(!kbOn||!kbEl)return;var c=kbCaps();if(c!==kbCapsSent){kbCapsSent=c;kbSend({op:'caps',v:c})}if(kbKind(kbEl)==='rich')rememberNoteSelection()});
function kbDo(f){var el=kbEl;if(!kbOn||!el||!el.isConnected)return null;if(document.activeElement!==el)el.focus({preventScroll:true});try{f(el)}catch(e){}var c=kbCaps();kbCapsSent=c;return c}
var kbWords=0;
function kbSome(el){if(kbKind(el)==='rich')return !getSelection().isCollapsed;try{return el.selectionStart!==el.selectionEnd}catch(e){return false}}
function kbCmd(name,v){return document.execCommand(name,false,v)}
window.__lk={
 t:function(s){return kbDo(function(el){var now=Date.now(),b;
  if(s===' '&&now-kbSpaceAt<700&&!kbNum(el)&&(b=kbBefore(el))&&/[\p{L}\p{N})"»”%₼]\s$/u.test(b)){kbSpaceAt=0;kbCmd('delete');kbCmd('insertText','. ');return}
  kbSpaceAt=s===' '?now:0;kbCmd('insertText',s)})},
 del:function(){return kbDo(function(){kbSpaceAt=0;kbCmd('delete')})},
 delw:function(){return kbDo(function(){getSelection().modify('extend','backward','word');kbCmd('delete')})},
 cur:function(n){return kbDo(function(el){var s=getSelection();if(kbSome(el)){s.modify('move',n>0?'forward':'backward','character');n+=n>0?-1:1}for(var i=Math.abs(n);i>0;i--)s.modify('move',n>0?'forward':'backward','character')})},
 selw:function(n){return kbDo(function(el){var s=getSelection();kbWords=Math.max(0,kbWords+n);if(kbSome(el))s.modify('move','forward','character');for(var i=kbWords;i>0;i--)s.modify('extend','backward','word')})},
 dels:function(){return kbDo(function(el){kbWords=0;if(kbSome(el))kbCmd('delete')})},
 enter:function(){return kbDo(function(el){kbSpaceAt=0;var k=kbKind(el);if(k==='rich'){kbCmd('insertParagraph');return}if(k==='area'){kbCmd('insertText','\n');return}
  var go=el.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',code:'Enter',bubbles:true,cancelable:true}));if(!go)return;var nx=kbNext(el);if(nx){nx.focus();return}
  if(!el.form){el.blur();return}var f=el.form,b=f.querySelector('[type=submit],button:not([type])');if(f.requestSubmit){if(b&&b.type==='submit')f.requestSubmit(b);else f.requestSubmit()}else if(b)b.click()})},
 ime:function(v){kbIme=!!v;kbDraw();if(kbIme&&kbEl&&!kbOn)kbSee()},
 system:function(){kbStop(true)},
 closed:function(){if(!kbOn)return;var el=kbEl;kbOn=false;if(el)el.blur();kbBack(el);kbDraw()},
 start:function(){kbStart()},
 state:function(){return {on:kbOn,ime:kbIme,el:!!kbEl}}};
'''

once("v8Version='7.7.0'", "v8Version='7.8.0'")
once('\ninit();\n})();', '\n' + PERF_JS + '/*KB_JS*/' + '\ninit();\n})();')

s = s.replace('/*KB_CSS*/', KB_CSS).replace('/*KB_JS*/', KB_JS)
open(dst, 'w', encoding='utf-8').write(s)
print('ok', len(s))
