// Lira 7.8.0: Lira keyboard (page side), sheets, strip, reminders, no live blur.
// usage: node ui_test_83.js app83.html [app82.html]
const {chromium}=require('playwright');const fs=require('fs');
const inject=h=>h.replace('\ninit();\n})();','\nwindow.__ev=function(s){return eval(s)};\ninit();\n})();');
let fails=0;const ok=(c,m,x)=>{if(!c){fails++;console.log('FAIL',m,x===undefined?'':JSON.stringify(x))}else console.log('ok  ',m)};
const eq=(a,b,m)=>ok(JSON.stringify(a)===JSON.stringify(b),m,{got:a,want:b});
(async()=>{const b=await chromium.launch();
async function open(file,native,opts){const ctx=await b.newContext(Object.assign({viewport:{width:390,height:844},isMobile:true,hasTouch:true},opts||{}));const pg=await ctx.newPage();const errs=[];pg.on('pageerror',e=>errs.push(e.message));pg.on('console',m=>{if(m.type()==='error')errs.push(m.text())});
 await pg.addInitScript(n=>{window.__sent=[];window.__alarms=[];window.__cfg=[];window.LiraST={status:()=>'{}',apps:()=>'[]',usage:()=>'{}',icon:()=>'',takeInbox:()=>'[]',setConfig:j=>{window.__cfg.push(j);return true}};
  if(n)window.LiraN={kb:j=>{window.__sent.push(JSON.parse(j));return true},alarms:j=>{window.__alarms.push(JSON.parse(j));return true}}},native);
 await pg.route('https://notes.local/**',r=>r.fulfill({contentType:'text/html',body:inject(fs.readFileSync(file,'utf8'))}));await pg.goto('https://notes.local/');await pg.waitForTimeout(2600);
 return {ctx,pg,errs,ev:s=>pg.evaluate(x=>window.__ev(x),s),lk:s=>pg.evaluate(x=>(0,eval)('__lk.'+x),s),last:()=>pg.evaluate(()=>window.__sent[window.__sent.length-1])}}
const type=async(t,s)=>{for(const c of s)await t.lk('t('+JSON.stringify(c)+')')};

{const t=await open(process.argv[2],true),{pg,ev,lk}=t;
 ok(!/backdrop-filter\s*:/.test(fs.readFileSync(process.argv[2],'utf8')),'no live blur anywhere in the page');
 // ---- the system keyboard is the default, the small button is on the right
 await ev(`moneyModal('expense')`);await pg.waitForTimeout(600);
 await pg.locator('input[name=amount]').tap();
 eq(await pg.evaluate(()=>window.__sent.length),0,'opening a field does not touch the system keyboard');
 ok(await pg.locator('.kb-btn.on').count()===0,'no switch while no keyboard is up');
 await lk('ime(true)');ok(await pg.locator('.kb-btn.on').isVisible(),'switch appears with the system keyboard');
 const bx=await pg.locator('.kb-btn').boundingBox();ok(bx.x+bx.width>390-14&&bx.width<100&&bx.height<=36,'switch is small and on the right',bx);
 ok(await pg.evaluate(()=>getComputedStyle(document.querySelector('.nav')).visibility)==='hidden','bottom strip steps aside');
 await pg.locator('.kb-btn').tap();await pg.waitForTimeout(80);
 eq(await t.last(),{op:'show',mode:'num',dot:',',enter:'next',caps:false},'amount: number keys, Enter goes on');
 eq(await pg.evaluate(()=>[document.activeElement.name,document.activeElement.getAttribute('inputmode')]),['amount','none'],'field keeps focus, system keyboard is asked to stay away');
 await lk('ime(false)');
 await type(t,'12,5');eq(await pg.inputValue('input[name=amount]'),'12,5','typing into the amount');
 await lk('del()');await lk("t('7')");eq(await pg.inputValue('input[name=amount]'),'12,7','backspace');
 await lk('cur(-2)');await lk("t('9')");eq(await pg.inputValue('input[name=amount]'),'129,7','caret moves by swipe');
 await lk('enter()');await pg.waitForTimeout(120);
 eq(await pg.evaluate(()=>document.activeElement.name),'note','Enter goes to the next field');
 eq(await t.last(),{op:'show',mode:'text',dot:',',enter:'nl',caps:true},'description: letters, capital first');
 eq(await pg.evaluate(()=>document.querySelector('input[name=amount]').getAttribute('inputmode')),'decimal','previous field gets its keyboard type back');
 eq(await lk("t('П')"),false,'no capital after a letter');await type(t,'ривет');await lk("t(' ')");eq(await lk("t(' ')"),true,'two spaces make a full stop, capital next');
 await type(t,'Как дела');eq(await pg.inputValue('textarea[name=note]'),'Привет. Как дела','text in the description');
 await lk('selw(1)');await lk('dels()');eq(await pg.inputValue('textarea[name=note]'),'Привет. Как ','swipe left on backspace takes a word');
 await lk('selw(2)');await lk('selw(-2)');await lk('dels()');eq(await pg.inputValue('textarea[name=note]'),'Привет. Как ','and can be taken back');
 await lk('delw()');eq((await pg.inputValue('textarea[name=note]')).trim(),'Привет.','long backspace takes words');
 await lk('enter()');ok(/\n$/.test(await pg.inputValue('textarea[name=note]')),'Enter is a new line in a big field');
 await type(t,'👍');await lk('del()');ok(!/[\ud800-\udfff]/.test(await pg.inputValue('textarea[name=note]')),'an emoji goes in one press');
 await lk('system()');eq(await t.last(),{op:'hide',ime:true},'back to the system keyboard');
 eq(await pg.evaluate(()=>[document.activeElement.name,document.activeElement.getAttribute('inputmode')]),['note',null],'same field, system keyboard type restored');
 await lk('ime(true)');ok(await pg.locator('.kb-btn.on').isVisible(),'switch is there again');
 // operation really saved with what was typed; listeners (change) fire
 await pg.evaluate(()=>{window.__chg=0;document.querySelector('input[name=amount]').addEventListener('change',()=>window.__chg++)});
 await pg.locator('input[name=amount]').tap();await pg.waitForTimeout(80);await lk('start()');for(let i=0;i<8;i++){await lk('cur(5)');await lk('del()')}await type(t,'15');
 await lk('closed()');await pg.waitForTimeout(120);eq(await pg.evaluate(()=>window.__chg),1,'change event fires after typing');
 eq(await lk('state()'),{on:false,ime:true,el:false},'Back closes the keyboard and leaves the field');
 await ev(`S.balances.AZN=100;save();1`);await pg.locator('#modalBody .primary').tap();await pg.waitForTimeout(500);
 eq(await ev(`[S.ops[0].amount,S.ops[0].note.trim(),S.balances.AZN]`),[15,'Привет.',85],'expense is saved with the typed values');
 // ---- date field, search, Enter = save, note editor
 await ev(`goalModal&&0`).catch(()=>{});
 await ev(`moneyModal('income')`);await pg.waitForTimeout(500);await pg.locator('.radio-tile').nth(1).tap();await pg.waitForTimeout(100);
 await pg.locator('.dt-text').first().tap();await pg.waitForTimeout(80);await lk('ime(true)');await lk('start()');eq((await t.last()).dot,'.','date field: number keys with a dot');
 await pg.evaluate(()=>{document.activeElement.select()});await type(t,'01122026');eq(await pg.inputValue('.dt-text >> nth=0'),'01.12.2026','date dots are put in as with the system keyboard');
 await lk('closed()');await ev('closeModal()');await pg.waitForTimeout(400);
 await ev(`habitModal()`);await pg.waitForTimeout(500);await pg.locator('input[name=title]').tap();await lk('start()');await type(t,'Читать');
 await ev(`navigate('notes')`);await ev('closeModal()');await pg.waitForTimeout(200);eq((await t.last()).op,'hide','closing the sheet closes the keyboard');
 await pg.waitForTimeout(300);
 await ev(`historyModal()`);await pg.waitForTimeout(500);await pg.locator('#v8HistQuery').tap();await pg.waitForTimeout(60);await lk('start()');eq((await t.last()).enter,'done','search field');await type(t,'прив');
 ok(await pg.locator('#v8HistList .op').count()===1,'search filters while typing');await lk('enter()');await pg.waitForTimeout(150);eq((await t.last()),{op:'hide',ime:false},'Enter in search closes the keyboard');
 await ev('closeModal()');await pg.waitForTimeout(400);
 await ev(`navigate('notes')`);await pg.waitForTimeout(500);await pg.locator('[data-action=newnote],[data-action=note-new],#content .primary').first().tap();await pg.waitForTimeout(500);
 await pg.locator('#noteEditor').tap();await pg.waitForTimeout(80);await lk('start()');eq((await t.last()).caps,true,'note: capital first');await type(t,'Первая');await lk('enter()');await type(t,'Вторая');
 eq((await pg.evaluate(()=>document.getElementById('noteEditor').innerText)).replace(/\n+/g,'|').trim(),'Первая|Вторая','note editor: lines');
 await pg.locator('#noteTitle').tap();await pg.waitForTimeout(80);await type(t,'Заметка');await pg.waitForTimeout(900);
 await lk('closed()');await ev('closeNote()');await pg.waitForTimeout(300);ok(await ev(`S.notes.some(n=>n.title==='Заметка'&&/Первая/.test(n.body||n.html||''))`),'note is saved',await ev('S.notes[0]'));
 // ---- strip, sheets, reminders, island settings
 const oldNav=await ev(`v83OldNav();Array.from($('navigation').children).map(b=>b.dataset.page+':'+b.textContent)`);await ev(`delete $('navigation').dataset.v83;v83NavPage=null;render()`);
 for(const p of ['home','wallets','limits','goals','habits','sleep','routine','plan','daily','notes','more','screen']){const r=await ev(`navigate('${p}');[Array.from($('navigation').children).map(b=>b.dataset.page+':'+b.textContent),Array.from($('navigation').querySelectorAll('[aria-current="page"]')).map(b=>b.dataset.page)]`);
  if(JSON.stringify(r)!==JSON.stringify([oldNav,[p==='screen'?'more':p]]))ok(false,'strip on '+p,r)}ok(true,'strip shows every section');
 await pg.waitForTimeout(700);const vis=await pg.evaluate(()=>{const n=document.getElementById('navigation').getBoundingClientRect(),c=document.querySelector('.nav-item[aria-current=page]').getBoundingClientRect();return c.left>=n.left-1&&c.right<=n.right+1});ok(vis,'current section is scrolled into view');
 await ev(`navigate('home');historyModal()`);await pg.waitForTimeout(500);await ev('closeModal()');eq(await pg.evaluate(()=>[document.getElementById('v8HistList'),document.getElementById('overlay').className]),[null,'overlay closing'],'sheet slides away, already empty for the code');
 await ev(`historyModal()`);await pg.waitForTimeout(450);ok(await pg.evaluate(()=>document.querySelectorAll('#v8HistList .op').length>0&&document.getElementById('overlay').className==='overlay open'),'a sheet reopened at once stays');
 await ev('closeModal()');await pg.waitForTimeout(400);eq(await pg.evaluate(()=>[document.getElementById('modalBody').innerHTML,document.getElementById('overlay').className]),['','overlay'],'closed sheet is emptied');
 await ev(`moneyModal('expense')`);await pg.waitForTimeout(500);const sc=await pg.evaluate(()=>{const s=document.querySelector('.overlay .sheet');s.scrollTop=300;return s.scrollTop});await ev('closeModal()');await pg.waitForTimeout(100);await ev(`moneyModal('income')`);await pg.waitForTimeout(500);
 ok(sc>100&&await pg.evaluate(()=>document.querySelector('.overlay .sheet').scrollTop)===0,'a new sheet opens at its top, not where the last one was left ('+sc+')');await ev('closeModal()');await pg.waitForTimeout(400);
 await pg.evaluate(()=>{window.__alarms=[]});await ev(`S.habits=[{id:'h1',title:'Вода & чай',time:'09:00',days:[1,3],records:{}}];syncHabitAlarms();1`);await pg.waitForTimeout(60);
 const al=await pg.evaluate(()=>window.__alarms);ok(al.length===1&&al[0].filter(x=>/^schedule/.test(x)).length===2&&al[0].some(x=>x.startsWith('cancel?id=h1%3A0'))&&al[0].some(x=>x.includes('title='+encodeURIComponent('Вода & чай'))),'reminders go in one call',al);
 ok(await pg.locator('iframe').count()===0,'no helper frames left');
 await pg.evaluate(()=>{window.__cfg=[]});await ev(`v75Curfew().on=true;save();stPush();window.__cfg.length`).then(n=>eq(n,0,'island settings do not hold up the tap'));await pg.waitForTimeout(1100);eq(await pg.evaluate(()=>window.__cfg.length),1,'and are sent right after');
 eq(t.errs,[],'no errors');await t.ctx.close()}
// 2. without the Android side (older shell): everything as before
{const t=await open(process.argv[2],false);await t.ev(`moneyModal('expense')`);await t.pg.waitForTimeout(500);await t.pg.locator('input[name=amount]').tap();await t.lk('ime(true)');ok(await t.pg.locator('.kb-btn').count()===0,'no switch without the Android side');
 await t.pg.keyboard.type('5');eq(await t.pg.inputValue('input[name=amount]'),'5','plain typing works');eq(t.errs.filter(e=>!/lirahabit|ERR_UNKNOWN|Framing/.test(e)),[],'no errors');await t.ctx.close()}
await b.close();console.log(fails?'FAILED '+fails:'ALL OK');process.exit(fails?1:0)})();
