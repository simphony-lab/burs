// Lira 7.7.0: launch animation + speed-ups that must not change results or looks.
// usage: node ui_test_82.js app82.html outDir
const {chromium}=require('playwright');const fs=require('fs');
(async()=>{const b=await chromium.launch();const out=process.argv[3];fs.mkdirSync(out,{recursive:true});
const raw=fs.readFileSync(process.argv[2],'utf8');
const inject=h=>h.replace('\ninit();\n})();','\nwindow.__ev=function(s){return eval(s)};\ninit();\n})();');
let fails=0;const ok=(c,m)=>{if(!c){fails++;console.log('FAIL',m)}else console.log('ok  ',m)};
async function open(html,opts={}){const ctx=await b.newContext(Object.assign({viewport:{width:390,height:844},deviceScaleFactor:2},opts));const pg=await ctx.newPage();
 const errs=[];pg.on('pageerror',e=>errs.push(e.message));pg.on('console',m=>{if(m.type()==='error')errs.push(m.text())});pg.on('dialog',d=>{errs.push('dialog '+d.message());d.dismiss()});
 await pg.route('https://notes.local/**',r=>r.fulfill({contentType:'text/html',body:html}));await pg.goto('https://notes.local/');return {ctx,pg,errs}}

// 1. normal launch
{const {ctx,pg,errs}=await open(inject(raw));
 ok(await pg.evaluate(()=>!!document.getElementById('lira-intro')&&document.documentElement.classList.contains('li-wait')||document.documentElement.classList.contains('li-in')),'curtain is up at start');
 await pg.waitForTimeout(250);await pg.screenshot({path:out+'/1_intro.png'});
 ok(await pg.evaluate(()=>getComputedStyle(document.getElementById('lira-intro')).pointerEvents==='auto'),'taps are held while the curtain is up');
 const fontOk=await pg.evaluate(()=>document.fonts.check('800 58px Onest'));ok(fontOk,'wordmark uses the embedded Onest font');
 await pg.waitForTimeout(800);await pg.screenshot({path:out+'/2_flight.png'});
 ok(await pg.evaluate(()=>{const i=document.getElementById('lira-intro');return !i||getComputedStyle(i).pointerEvents==='none'}),'app takes taps once the reveal starts');
 await pg.waitForTimeout(1300);
 const st=await pg.evaluate(()=>{const q=s=>document.querySelector(s),cs=e=>getComputedStyle(e);return {intro:!!document.getElementById('lira-intro'),cls:document.documentElement.className,
  brand:cs(q('.topbar .brand>span:last-child')).opacity,content:cs(q('#content')).opacity,contentT:cs(q('#content')).transform,nav:cs(q('.nav')).transform,navO:cs(q('.nav')).opacity,mini:cs(q('.topbar .top-mini')).opacity}});
 ok(!st.intro,'curtain removed after the entrance');ok(!/\bli-/.test(st.cls),'no launch classes left: "'+st.cls+'"');
 ok(st.brand==='1'&&st.content==='1'&&st.navO==='1'&&st.mini==='1','header, content, strip fully visible');ok(st.contentT==='none'&&st.nav==='none','no transforms left on content or strip');
 await pg.screenshot({path:out+'/3_done.png'});
 // tap works afterwards
 await pg.click('#navigation [data-page="wallets"]');await pg.waitForTimeout(400);ok(await pg.evaluate(()=>window.__ev('page'))==='wallets','strip responds after launch');
 ok(/^7\.[7-9]\.\d+$/.test(await pg.evaluate(()=>window.__ev('v8Version'))),'version 7.7+');
 await pg.evaluate(()=>window.__ev("navigate('more')"));await pg.waitForTimeout(300);ok((await pg.textContent('#content')).includes('Лира '+await pg.evaluate(()=>window.__ev('v8Version'))),'about card shows the version');
 // 7.8: the glass is painted, nothing on screen asks for a live blur
 const bf=await pg.evaluate(()=>{const g=document.querySelector('#content .glass');const n=document.querySelector('.nav');return [g&&getComputedStyle(g).backdropFilter,getComputedStyle(n).backdropFilter]});
 ok(bf[0]==='none','in-page glass card: no live filter ('+bf[0]+')');ok(bf[1]==='none','bottom strip: no live filter ('+bf[1]+')');
 await pg.evaluate(()=>window.__ev("historyModal()"));await pg.waitForTimeout(500);
 ok(await pg.evaluate(()=>['.sheet','.hist-tools'].every(q=>{const s=getComputedStyle(document.querySelector(q));return s.backdropFilter==='none'&&/^rgb\(/.test(s.backgroundColor)})),'history sheet and its sticky toolbar are solid, no live filter');
 await pg.evaluate(()=>window.__ev("closeModal()"));
 // speed-ups give identical results
 const eq=await pg.evaluate(()=>{const E=window.__ev;let bad=0,n=0;const zones=['Asia/Baku','Europe/Berlin','America/New_York','America/St_Johns','Australia/Lord_Howe'];
  for(const z of zones){E("S.timezone="+JSON.stringify(z));for(let i=0;i<400;i++){const t=Date.UTC(2020,0,1)+i*7919*60000;const a=JSON.stringify(E('v6Parts')(t)),b2=JSON.stringify(E('v82RawParts')(t,z));n++;if(a!==b2)bad++}}
  E("S.timezone='Asia/Baku'");for(let i=0;i<3000;i++){const x=(i%2?-1:1)*Math.pow(10,(i%11)-3)*(i*0.37%7);for(const m of [undefined,0,2,4,6]){n++;const d=m==null?2:Math.max(0,Math.min(6,m));if(E('money')(x,m)!==(Number(x)||0).toLocaleString('ru-RU',{minimumFractionDigits:Math.min(2,d),maximumFractionDigits:d}))bad++}}
  return [n,bad]});
 ok(eq[1]===0,'time-zone and amount formatting identical to the slow path ('+eq[0]+' checks)');
 ok(errs.length===0,'no JS errors '+errs.join(' | '));await ctx.close()}

// 2. reduced motion: no flight, curtain gone quickly
{const {ctx,pg,errs}=await open(inject(raw),{reducedMotion:'reduce'});await pg.waitForTimeout(1300);
 ok(!(await pg.evaluate(()=>!!document.getElementById('lira-intro'))),'reduced motion: curtain gone within 1.3 s');ok(errs.length===0,'reduced motion: no errors');await ctx.close()}

// 3. the app script fails -> the curtain still lifts
{const broken=raw.replace('\ninit();\n})();','\nthrow new Error("simulated failure");\n})();');const {ctx,pg}=await open(broken);await pg.waitForTimeout(3600);
 ok(!(await pg.evaluate(()=>!!document.getElementById('lira-intro'))),'if the app script fails, the curtain is still removed');await ctx.close()}

// 4. the launch script itself never runs -> CSS lifts the curtain
{const noIntroJs=raw.replace(/<script>\n\/\* Lira 7\.7 — launch[\s\S]*?<\/script>\n/,'');const {ctx,pg}=await open(noIntroJs);await pg.waitForTimeout(5200);
 ok(await pg.evaluate(()=>{const i=document.getElementById('lira-intro');return !i||getComputedStyle(i).visibility==='hidden'&&getComputedStyle(i).pointerEvents==='none'}),'without the launch script the curtain hides itself (CSS safety)');await ctx.close()}

await b.close();console.log(fails?fails+' FAILED':'ALL PASSED');process.exit(fails?1:0)})();
