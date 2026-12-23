// Screenshots of every Lira section and the main sheets with realistic sample data.
// usage: node ui_shots.js app.html outDir [theme]
const {chromium}=require('playwright');const fs=require('fs');
(async()=>{
const b=await chromium.launch();const out=process.argv[3];fs.mkdirSync(out,{recursive:true});const theme=process.argv[4]||'aurora';
const html=fs.readFileSync(process.argv[2],'utf8').replace('\ninit();\n})();','\nwindow.__ev=function(s){return eval(s)};\ninit();\n})();');
const ctx=await b.newContext({viewport:{width:390,height:844},deviceScaleFactor:2});const pg=await ctx.newPage();
const errs=[];pg.on('pageerror',e=>errs.push(e.message));pg.on('console',m=>{if(m.type()==='error')errs.push(m.text())});
await pg.addInitScript(`(()=>{const apps=[['com.google.android.youtube','YouTube'],['org.telegram.messenger','Telegram'],['com.instagram.android','Instagram']];
 window.LiraST={status(){return JSON.stringify({v:1,usage:true,overlay:true,battery:true,a11y:false,sdk:34})},usage(){return JSON.stringify({'com.google.android.youtube':38*60000,'org.telegram.messenger':72*60000,'com.instagram.android':21*60000})},
 apps(){return JSON.stringify(apps.map(a=>({p:a[0],n:a[1]})))},icon(){return ''},getConfig(){return ''},setConfig(){return true},takeInbox(){return '[]'},openUsage(){},openOverlay(){},openBattery(){},openA11y(){}}})();`);
await pg.route('https://notes.local/**',r=>r.fulfill({contentType:'text/html',body:html}));await pg.goto('https://notes.local/');await pg.waitForTimeout(700);
const E=c=>pg.evaluate(c=>window.__ev(c),c);
await E(`(function(){var D=86400000,now=Date.now(),today=v6DateKey(now);
 S.currencies=[{id:'AZN',name:'Азербайджанский манат',code:'AZN',rate:1},{id:'USD',name:'Доллар США',code:'USD',rate:1.7},{id:'EUR',name:'Евро',code:'EUR',rate:1.85}];
 S.balances={AZN:2480.5,USD:640,EUR:210};S.ops=[];
 var cats=S.categories,inc=S.incomeCategories,notes=['Продукты на неделю','Такси до работы','Кофе с друзьями','Подписка','Аптека','','Обед','Кино'];
 for(var i=0;i<36;i++)S.ops.push({id:'o'+i,type:'expense',currency:i%7===0?'USD':'AZN',amount:Math.round((8+((i*37)%90))*100)/100,date:now-i*0.9*D-3600000*(i%5),category:cats[i%cats.length].id,note:notes[i%notes.length]});
 for(var j=0;j<4;j++)S.ops.push({id:'in'+j,type:'income',currency:'AZN',amount:2200,date:now-j*30*D-2*D,category:inc[0].id,note:'Зарплата'});
 S.ops.push({id:'x1',type:'exchange',currency:'AZN',amount:340,to:'USD',cross:0.588235,received:200,date:now-5*D});
 S.goals=[{id:'g1',title:'Отпуск в Грузии',target:3000,currency:'AZN',mode:'reserved',allocations:{AZN:900,USD:150},created:now-60*D},{id:'g2',title:'Новый ноутбук',target:2500,currency:'USD',mode:'all',allocations:{},created:now-20*D}];
 S.ops.push({id:'f1',type:'fund',currency:'AZN',amount:900,goal:'g1',note:'Отпуск в Грузии',date:now-10*D});
 S.ops.sort(function(a,b){return b.date-a.date});
 S.habits=[{id:'h1',title:'Читать 20 минут',time:'21:30',days:[0,1,2,3,4,5,6],records:{}},{id:'h2',title:'Тренировка',time:'',days:[1,3,5],records:{}},{id:'h3',title:'Пить воду',time:'10:00',days:[0,1,2,3,4,5,6],records:{}}];
 for(var k=1;k<=12;k++){S.habits[0].records[v6DateShift(today,-k)]='done';if(k%2)S.habits[2].records[v6DateShift(today,-k)]='done'}S.habits[0].records[today]='done';
 for(var d=0;d<7;d++)S.routines[d]=[{id:'r1'+d,title:'Утренняя зарядка',start:'07:00',end:'07:30',description:''},{id:'r2'+d,title:'Работа над проектом',start:'10:00',end:'13:00',description:''},{id:'r3'+d,title:'Прогулка',start:'18:30',end:'19:30',description:''}];
 S.notes=[{id:'n1',title:'Идеи для отпуска',body:'Тбилиси, Казбеги, вино в Кахетии',html:'Тбилиси, Казбеги, вино в Кахетии',updated:now-D,created:now-3*D},{id:'n2',title:'Список покупок',body:'Молоко, хлеб, сыр',html:'Молоко, хлеб, сыр',updated:now-2*D,created:now-2*D}];
 S.sleep.enabled=true;S.sleep.time='23:30';
 S.limits={total:{amount:1500,currency:'AZN',period:'month',updated:now},byCat:{}};S.limits.byCat[cats[0].id]={amount:400,currency:'AZN',period:'month',updated:now};S.limits.byCat[cats[2].id]={amount:120,currency:'AZN',period:'week',updated:now};
 var c=stCfg();c.limits={'com.google.android.youtube':45,'org.telegram.messenger':60};v75Curfew().on=true;
 setTheme('${theme}');save();v7ArchiveToday();render()})()`);
const pages=['home','wallets','limits','goals','habits','sleep','routine','plan','daily','notes','more','screen'];
for(const p of pages){await E(`navigate('${p}')`);await pg.waitForTimeout(900);await pg.screenshot({path:`${out}/p_${p}.png`,fullPage:true})}
await E("navigate('home')");await pg.waitForTimeout(500);
await E("moneyModal('expense','AZN')");await pg.waitForTimeout(800);await pg.screenshot({path:`${out}/m_expense.png`});await E("closeModal()");await pg.waitForTimeout(400);
await E("historyModal()");await pg.waitForTimeout(800);await pg.screenshot({path:`${out}/m_history.png`});
await pg.locator('#v8HistList details.op').first().locator('summary').click();await pg.waitForTimeout(500);await pg.screenshot({path:`${out}/m_history_open.png`});await E("closeModal()");await pg.waitForTimeout(400);
await E("v76CatOpen('expense',S.categories[0].id,'')");await pg.waitForTimeout(800);await pg.screenshot({path:`${out}/m_category.png`});await E("closeModal()");await pg.waitForTimeout(400);
await E("navigate('habits')");await pg.waitForTimeout(400);await E("hbOpen('h1')");await pg.waitForTimeout(800);await pg.screenshot({path:`${out}/m_habit.png`});await E("closeModal()");await pg.waitForTimeout(400);
console.log(errs.length?'ERRORS: '+errs.join(' | '):'no errors');await b.close()})();
