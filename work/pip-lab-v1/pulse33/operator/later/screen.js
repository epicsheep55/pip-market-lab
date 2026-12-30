'use strict';
const $=id=>document.getElementById(id);
const dollars=v=>Math.abs(v).toLocaleString('en-US',{style:'currency',currency:'USD'});
const signed=(x,s=true)=> (x < -0.005?'−':x>0.005&&s?'+':'')+dollars(x);
const tone=x=>x>0.005?'plus':x< -0.005?'minus':'even';
const money=x=>'<b class="'+tone(x)+'">'+signed(x)+'</b>';
const month=['Aug','Sep','Oct','Nov'];
const names={defensive:'Four defensive sectors',sectors_us:'Sector leaders',equal:'Nine sectors',cash:'Cash',spy:'Hold SPY',index_trend:'SPY trend',ai_growth:'Selective NVDA & GOOGL',fixed_ai:'Fixed NVDA & GOOGL'};
const notes={
defensive:'Each month, choose the four sectors whose worst shared day was the least severe over the previous 252 sessions.',
sectors_us:'Hold up to four sector funds with the strongest qualifying price trends. Keep unused quarters in cash.',
equal:'Allocate one ninth to each sector fund, then rebalance at the start of each month.',
cash:'Hold cash without earning interest.',
spy:'Start with the index fund and keep it through November.',
index_trend:'Hold SPY when it ends the prior month above its 10-month average. Otherwise hold cash.',
ai_growth:'Put 10% in each company only when its trailing year beat both SPY and cash. Keep the remainder in SPY.',
fixed_ai:'Target 10% each in NVDA and GOOGL and 80% in SPY every month.'
};
function weights(obj){
 const w=Object.entries(obj);
 if(!w.length)return '100% cash';
 const list=w.map(([s,n])=>s+' '+(n*100).toLocaleString('en-US',{maximumFractionDigits:1})+'%');
 if(w.length===9)return 'Nine equal weights';
 if(w.length===4&&w.every(([,n])=>n===.25))return w.map(([s])=>s).join(' · ')+' at 25% each';
 const spare=1-w.reduce((a,t)=>a+t[1],0);
 if(spare>.001)list.push((100*spare).toFixed(0)+'% cash');
 return list.join(' · ');
}
function graph(r,b){
 const vals=x=>[model.start,...x.months.map(m=>m.closing)];
 const series=vals(r), market=vals(b);
 const high=Math.max(...series,...market),low=Math.min(...series,...market);
 const y=v=>157-144*(v-low)/Math.max(1,high-low);
 const path=(a,c,stroke=2.5)=>'<polyline fill="none" stroke="'+c+'" stroke-width="'+stroke+'" stroke-linejoin="round" vector-effect="non-scaling-stroke" points="'+a.map((v,i)=>[i*125,y(v)].join(',')).join(' ')+'"/>';
 const baseline='<line stroke="var(--muted)" x1="0" x2="500" y1="'+y(model.start)+'" y2="'+y(model.start)+'" stroke-width="1.2" stroke-dasharray="4 6"/>';
 $('graph').innerHTML=[0,125,250,375,500].map(x=>'<line x1="'+x+'" x2="'+x+'" y1="0" y2="170" stroke="#263341" stroke-dasharray="2 3"/>').join('')+baseline+path(market,'var(--blue)',2)+path(series,'var(--mint)')+series.map((v,i)=>'<circle cx="'+i*125+'" cy="'+y(v)+'" r="4.4" fill="var(--mint)" stroke="var(--panel)" stroke-width="1.5"><title>'+signed(v,false)+'</title></circle>').join('');
 const same=series.every((v,i)=>Math.abs(v-market[i])<.0001);
 $('range').textContent='Month-end balances span '+dollars(low)+' to '+dollars(high)+'. '+(same?'Both lines coincide.':r.purchases===0?'The selected line matches cash.':'');
 $('graph').setAttribute('aria-label','Start $40,000. '+month.map((x,i)=>x+' '+signed(series[i+1],false)+', SPY '+signed(market[i+1],false)).join('. '));
}
function stat(name,x){return '<div class="stat"><span>'+name+'</span>'+x+'</div>'}
function update(){
 const k=$('choice').value,level=$('high').checked?'20':'5';
 const a=model.accounts, r=a[k][level],b=a.spy[level];
 const cost=level==='5'?'$1 + 0.05% per side':'$1 + 0.20% per side';
 const best=month[r.months.findIndex(m=>m.net===r.best)];
 $('name').textContent=names[k];
 $('about').textContent=notes[k];
 $('end').textContent=dollars(r.final);
 $('change').textContent=signed(r.total_change);
 $('change').className='net '+tone(r.total_change);
 $('case-label').textContent=cost;
 $('explain').textContent=k==='cash'?'Cash earned no interest. There were no fees or changes.':r.total_change>0?'Removing '+best+' changes the gain to a loss. '+r.declines+' of four months lost money.':'The model finished below its starting balance. '+r.declines+' of four months lost money.';
 $('facts').innerHTML=stat('Average per month',money(r.avg))+stat('Compared with SPY',money(r.final-b.final))+stat('Total modeled fees','<b>'+dollars(r.fees)+'</b>')+stat('Peak decline','<b>'+(100*r.drawdown).toFixed(2)+'%</b>')+stat('Without best month',money(r.without_best))+stat('$4,000 months','<b>'+r.months_at_goal+' / 4</b>');
 $('goal').textContent='The $4,000 monthly average would require a final $56,000. This path finished '+dollars(56000-r.final)+' below it.';
 graph(r,b);
 $('month-header').textContent=names[k]+' · monthly changes';
 $('months').innerHTML=r.months.map((m,i)=>{
   const size=Math.abs(m.net)*50/4000;
   return '<div class="month"><h3>'+month[i]+'</h3>'+money(m.net)+'<div class="track" aria-hidden="true"><i class="'+tone(m.net)+'" style="width:'+size+'%;left:'+(m.net<0?50-size:50)+'%"></i></div><p>End '+dollars(m.closing)+'</p><p>Fees '+dollars(m.fees)+'</p><p class="weights">'+weights(model.targets[k][m.month])+'</p></div>';
 }).join('');
 $('excluding').textContent=k==='cash'?'All months ended with the original cash balance.':'Without '+best+', the other three changes sum to '+signed(r.without_best)+'. This check subtracts one month and leaves the original holdings unchanged. Percentages above show targets.';
 document.querySelectorAll('[data-case]').forEach(el=>{
   const row=el.dataset.case,d=a[row][level];
   el.classList.toggle('active',row===k);
   el.querySelector('button').setAttribute('aria-pressed',String(k===row));
   const cells=[dollars(d.final),signed(d.avg),(100*d.drawdown).toFixed(2)+'%',signed(d.without_best)];
   el.querySelectorAll('span.output').forEach((s,i)=>{
     s.textContent=cells[i];s.className='output '+(i===1?tone(d.avg):i===3?tone(d.without_best):'');
   });
 });
}
const headings=['End balance','Monthly avg.','Peak decline','Without best'];
$('compare-rows').innerHTML='<div class="row head" aria-hidden="true">Portfolio'+headings.map(h=>'<span>'+h+'</span>').join('')+'</div>';
for(const [k,name]of Object.entries(names)){
 $('choice').add(new Option(name,k));
 const el=document.createElement('div');el.className='row';el.dataset.case=k;
 el.innerHTML='<button type="button"></button>'+headings.map(x=>'<span><small>'+x+'</small><span class="output"></span></span>').join('');
 const btn=el.querySelector('button');btn.textContent=name;
 btn.addEventListener('click',()=>{$('choice').value=k;update();$('choice').focus({preventScroll:true});$('compare').scrollIntoView({block:'start'})});
 $('compare-rows').appendChild(el);
}
$('choice').addEventListener('change',update);
document.querySelectorAll('[name="cost"]').forEach(el=>el.addEventListener('change',update));
update();
