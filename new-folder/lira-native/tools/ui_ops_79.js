
/* ================= Lira 7.6 — delete operations, nav indicator, sticky header ================= */
Object.assign(v8ThemeBg,{aurora:'#060914',base:'#090d0f',yellow:'#0e0b06',mono:'#060606',amethyst:'#0b0711'});
// What deleting an operation has to give back. null-safe: {err} when it cannot be undone.
function v79Effects(o){var a=Number(o.amount)||0,c=o.currency,g;
 if(o.type==='expense')return {list:[['bal',c,a]]};
 if(o.type==='income')return {list:[['bal',c,-a]]};
 if(o.type==='exchange')return {list:[['bal',c,a],['bal',o.to,-(Number(o.received)||0)]]};
 if(o.type==='fund'||o.type==='unfund'){g=S.goals.find(function(x){return x.id===o.goal});if(!g)return {err:'Цель уже удалена — эту операцию убрать нельзя'};
  return {list:o.type==='fund'?[['bal',c,a],['goal',g.id,c,-a]]:[['bal',c,-a],['goal',g.id,c,a]]}}
 return {err:'Эту операцию нельзя удалить'}}
function v79Problem(list,sign){for(var i=0;i<list.length;i++){var e=list[i],d=e[e.length-1]*sign;
  if(e[0]==='bal'){if(!S.currencies.some(function(c){return c.id===e[1]}))return 'Валюта операции удалена';if(available(e[1])+d<-1e-7)return 'Не хватает '+cur(e[1]).code+': эти деньги уже потрачены или отложены. Доступно '+compact(available(e[1]))+' '+cur(e[1]).code}
  else{var g=S.goals.find(function(x){return x.id===e[1]});if(!g)return 'Цель удалена';if(funded(g,e[2])+d<-1e-7)return 'На цели уже меньше этой суммы'}}return ''}
function v79Apply(list,sign){list.forEach(function(e){var d=e[e.length-1]*sign;
 if(e[0]==='bal')S.balances[e[1]]=norm(available(e[1])+d);
 else{var g=S.goals.find(function(x){return x.id===e[1]});if(!g)return;g.allocations=g.allocations||{};var v=norm(funded(g,e[2])+d);if(Math.abs(v)<1e-9)delete g.allocations[e[2]];else g.allocations[e[2]]=v}})}
function v79Undo(text,fn){var el=$('toast');clearTimeout(toaster);el.innerHTML='<span>'+h(text)+'</span><button type="button" class="toast-act">Вернуть</button>';el.classList.add('show','act');
 el.querySelector('.toast-act').onclick=function(e){e.stopPropagation();clearTimeout(toaster);el.classList.remove('show','act');fn()};toaster=setTimeout(function(){el.classList.remove('show','act')},6500)}
var v79OldToast=toast;toast=function(s){var el=$('toast');if(el)el.classList.remove('act');v79OldToast(s)};
function v79Delete(id){var o=S.ops.find(function(x){return x.id===id});if(!o)return;var eff=v79Effects(o);if(eff.err){toast(eff.err);return}var bad=v79Problem(eff.list,1);if(bad){toast(bad);return}
 var kind={expense:'расход',income:'пополнение',exchange:'обмен',fund:'перевод в цель',unfund:'возврат из цели'}[o.type],amt=compact(o.amount)+' '+cur(o.currency).code;
 var sub=o.type==='expense'?amt+' вернутся на баланс.':o.type==='income'?amt+' спишутся с баланса.':o.type==='exchange'?'Обмен отменится: '+amt+' вернутся, '+compact(o.received)+' '+cur(o.to).code+' спишутся.':o.type==='fund'?amt+' вернутся из цели на баланс.':amt+' снова уйдут в цель.';
 liraAsk('Удалить '+kind+'? '+sub,function(){var e2=v79Effects(o);if(e2.err||v79Problem(e2.list,1)){toast(e2.err||v79Problem(e2.list,1));return}
  var idx=S.ops.indexOf(o);if(idx<0)return;v79Apply(e2.list,1);S.ops.splice(idx,1);if(!save()){v79Apply(e2.list,-1);S.ops.splice(idx,0,o);return}render();if($('v8HistList'))v8HistDraw();if($('v76Cat'))v76CatDraw();
  v79Undo({expense:'Расход удалён',income:'Пополнение удалено',exchange:'Обмен отменён',fund:'Перевод в цель удалён',unfund:'Возврат из цели удалён'}[o.type],function(){var e3=v79Effects(o);if(e3.err||v79Problem(e3.list,-1)){toast('Не получилось вернуть: баланс уже изменился');return}
   v79Apply(e3.list,-1);S.ops.push(o);S.ops.sort(function(a,b){return (Number(b.date)||0)-(Number(a.date)||0)});if(save()){render();if($('v8HistList'))v8HistDraw();if($('v76Cat'))v76CatDraw();toast('Операция возвращена')}})})}
var v79OldOpRow=opRow;opRow=function(o,opt){var html=v79OldOpRow(o,opt);if(!o||!o.id||!/^(expense|income|exchange|fund|unfund)$/.test(o.type))return html;
 var btn='<div class="op-acts"><button type="button" class="op-del" data-action="v79opDel" data-id="'+h(o.id)+'">'+ico('trash',true)+'Удалить</button></div>';
 var i=html.lastIndexOf('</div></details>');return i<0?html:html.slice(0,i)+btn+html.slice(i)};
var v79OldHandle=handleAction;handleAction=function(e){var b=e.target.closest('[data-page],[data-action]'),a=b&&b.dataset.action;if(a==='v79opDel'){e.preventDefault();v79Delete(b.dataset.id);return}v79OldHandle(e)};
// nav: a highlight that slides from the previous section to the new one
var v79Nav=null;var v79OldRenderNav=renderNav;renderNav=function(){v79OldRenderNav();var bar=$('navigation');if(!bar)return;var old=bar.querySelector('.nav-ind');if(old)old.remove();
 var cur=bar.querySelector('[aria-current="page"]'),ind=document.createElement('i');ind.className='nav-ind';ind.setAttribute('aria-hidden','true');bar.insertBefore(ind,bar.firstChild);
 if(!cur){ind.style.opacity='0';return}var x=cur.offsetLeft,w=cur.offsetWidth;
 if(v79Nav&&(v79Nav[0]!==x||v79Nav[1]!==w)){ind.style.transition='none';ind.style.transform='translateX('+v79Nav[0]+'px)';ind.style.width=v79Nav[1]+'px';void ind.offsetWidth;ind.style.transition=''}
 ind.style.transform='translateX('+x+'px)';ind.style.width=w+'px';v79Nav=[x,w]};
window.addEventListener('scroll',function(){var t=document.querySelector('.topbar');if(t)t.classList.toggle('scrolled',window.scrollY>6)},{passive:true});
