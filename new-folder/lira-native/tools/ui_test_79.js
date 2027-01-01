// Lira 7.6.0: deleting operations (balances, goals, limits, undo) + redesign smoke checks.
const {chromium}=require('playwright');const fs=require('fs');
(async()=>{const b=await chromium.launch();const out=process.argv[3];fs.mkdirSync(out,{recursive:true});
const html=fs.readFileSync(process.argv[2],'utf8').replace('\ninit();\n})();','\nwindow.__ev=function(s){return eval(s)};\ninit();\n})();');
const pg=await (await b.newContext({viewport:{width:390,height:844},deviceScaleFactor:2})).newPage();
const errs=[],dialogs=[];pg.on('pageerror',e=>errs.push(e.message));pg.on('console',m=>{if(m.type()==='error')errs.push(m.text())});pg.on('dialog',d=>{dialogs.push(d.message());d.dismiss()});
await pg.route('https://notes.local/**',r=>r.fulfill({contentType:'text/html',body:html}));await pg.goto('https://notes.local/');await pg.waitForTimeout(800);
const E=c=>pg.evaluate(c=>window.__ev(c),c);let fails=0;const ok=(c,m)=>{if(!c){fails++;console.log('FAIL',m)}else console.log('ok  ',m)};
const bal=id=>E(`available('${id}')`);
await E(`(function(){var D=86400000,n=Date.now();S.currencies=[{id:'AZN',name:'Манат',code:'AZN',rate:1},{id:'USD',name:'Доллар',code:'USD',rate:1.7}];S.balances={AZN:1000,USD:50};S.ops=[];
 S.ops.push({id:'ex',type:'expense',currency:'AZN',amount:100,date:n-1000,category:S.categories[0].id,note:'Обед'});
 S.ops.push({id:'inc',type:'income',currency:'USD',amount:200,date:n-2*D,category:S.incomeCategories[0].id});
 S.ops.push({id:'xch',type:'exchange',currency:'AZN',amount:170,to:'USD',cross:1/1.7,received:100,date:n-3*D});
 S.goals=[{id:'g1',title:'Отпуск',target:1000,currency:'AZN',mode:'reserved',allocations:{AZN:300}}];S.ops.push({id:'fnd',type:'fund',currency:'AZN',amount:300,goal:'g1',note:'Отпуск',date:n-4*D});
 S.limits={total:{amount:500,currency:'AZN',period:'month',updated:n},byCat:{}};save();render()})()`);
ok(/^7\.[6-9]\.\d+$/.test(await E("v8Version")),'version 7.6+: '+await E("v8Version"));
ok(await pg.evaluate(()=>document.fonts.check('16px Onest')),'Onest font loaded from the app itself');
ok(await pg.evaluate(()=>getComputedStyle(document.body).fontFamily.startsWith('Onest')),'body uses Onest');
const spent0=await E("v9Status(v9State().total,null).spent");
// delete expense through the UI
await E("historyModal()");await pg.waitForTimeout(500);
await pg.locator('#v8HistList details.op').first().locator('summary').click();await pg.waitForTimeout(300);
ok(await pg.isVisible('#v8HistList .op-del[data-id="ex"]'),'delete button inside the opened operation');
await pg.screenshot({path:out+'/1_op_open.png'});
await pg.click('#v8HistList .op-del[data-id="ex"]');await pg.waitForTimeout(450);ok((await pg.textContent('.la-card h3'))==='Удалить расход?','Lira dialog asks: '+await pg.textContent('.la-card h3'));
ok((await pg.textContent('.la-card p')).includes('100 AZN вернутся на баланс')||(await pg.textContent('.la-card p')).includes('вернутся на баланс'),'dialog explains the balance');
await pg.screenshot({path:out+'/2_confirm.png'});
await pg.click('.la-no');await pg.waitForTimeout(300);ok(await E("S.ops.some(function(o){return o.id==='ex'})")&&await bal('AZN')===1000,'cancel keeps it');
await pg.click('#v8HistList .op-del[data-id="ex"]');await pg.waitForTimeout(350);await pg.click('.la-yes');await pg.waitForTimeout(500);
ok(!(await E("S.ops.some(function(o){return o.id==='ex'})")),'expense removed');ok(await bal('AZN')===1100,'100 AZN back on the balance: '+await bal('AZN'));
ok(await pg.locator('#v8HistList [data-id="ex"]').count()===0,'history list refreshed');
ok(await E("v9Status(v9State().total,null).spent")===spent0-100,'limit spent recalculated');
ok(await pg.isVisible('.toast.act .toast-act'),'toast offers Вернуть');await pg.screenshot({path:out+'/3_undo.png'});
await pg.click('.toast-act');await pg.waitForTimeout(400);
ok(await E("S.ops.some(function(o){return o.id==='ex'})")&&await bal('AZN')===1000,'undo restores operation and balance');
ok(await E("S.ops[0].id")==='ex','restored in date order');
// income that was already spent cannot be removed
await E("S.balances.USD=50;save()");await E("v79Delete('inc')");await pg.waitForTimeout(300);
ok(!(await pg.isVisible('.la-over'))&&(await pg.textContent('#toast')).includes('Не хватает USD'),'income already spent: explained, not deleted');ok(await E("S.ops.some(function(o){return o.id==='inc'})"),'income kept');
await E("S.balances.USD=300;save()");await E("v79Delete('inc')");await pg.waitForTimeout(300);await pg.click('.la-yes');await pg.waitForTimeout(400);
ok(await bal('USD')===100&&!(await E("S.ops.some(function(o){return o.id==='inc'})")),'income deleted when money is there');
// exchange
await E("v79Delete('xch')");await pg.waitForTimeout(300);ok((await pg.textContent('.la-card p')).includes('Обмен отменится'),'exchange wording');await pg.click('.la-yes');await pg.waitForTimeout(400);
ok(await bal('AZN')===1170&&await bal('USD')===0,'exchange reverted: AZN '+await bal('AZN')+' USD '+await bal('USD'));
// goal funding
await E("v79Delete('fnd')");await pg.waitForTimeout(300);await pg.click('.la-yes');await pg.waitForTimeout(400);
ok(await bal('AZN')===1470&&await E("funded(S.goals[0],'AZN')")===0,'fund reverted: money back from the goal');
await pg.click('.toast-act');await pg.waitForTimeout(400);ok(await bal('AZN')===1170&&await E("funded(S.goals[0],'AZN')")===300,'undo puts it back into the goal');
// goal deleted -> cannot delete its funding
await E("S.goals=[];save()");await E("v79Delete('fnd')");await pg.waitForTimeout(300);ok((await pg.textContent('#toast')).includes('Цель уже удалена'),'deleted goal explained');
await E("closeModal()");await pg.waitForTimeout(400);
// redesign smoke
// bottom strip (7.5 style, restored in 7.6.1): every section, the current one is always in view
ok(await pg.locator('#navigation .nav-item').count()===11,'strip has all 11 sections');
for(const p of ['home','limits','plan','daily','notes','more','screen']){await E("navigate('"+p+"')");await pg.waitForTimeout(500);
 ok(await pg.evaluate(()=>{const n=document.getElementById('navigation'),c=n.querySelector('[aria-current="page"]');if(!c)return false;const r=c.getBoundingClientRect(),nr=n.getBoundingClientRect();return r.left>=nr.left-1&&r.right<=nr.right+1}),'current strip item visible on '+p)}
ok(await pg.locator('.subnav,.nav-ind').count()===0,'no 7.6.0 sub-tabs or lens');
await E("navigate('home')");await pg.waitForTimeout(300);await pg.evaluate(()=>window.scrollTo(0,400));await pg.waitForTimeout(300);ok(await pg.evaluate(()=>document.querySelector('.topbar').classList.contains('scrolled')),'header becomes frosted on scroll');
await pg.evaluate(()=>window.scrollTo(0,0));
ok(dialogs.length===0,'no system dialogs');ok(errs.length===0,'no JS errors '+errs.join(' | '));
await b.close();console.log(fails?fails+' FAILED':'ALL PASSED');process.exit(fails?1:0)})();
