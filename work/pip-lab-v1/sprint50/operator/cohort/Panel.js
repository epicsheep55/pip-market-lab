'use strict';
const el=id=>document.getElementById(id);
const write=(id,msg)=>el(id).textContent=msg;
const dollars=(n,digits=2)=>Number(n).toLocaleString("en-US",{style:"currency",currency:"USD",minimumFractionDigits:digits,maximumFractionDigits:digits});
const change=n=>(n<0?'−':n>0?'+':'')+dollars(Math.abs(n));
const months="Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(' ');
const dateText=s=>months[Number(s.slice(5))-1]+' '+s.slice(0,4);
const labels=['January','February','March','April','May','June','July','August','September','October','November','December'];
const form=el('filters');
let current,rows,idx=Infinity;
function writeCase(to,focus=false){
  idx=Math.max(0,Math.min(rows.length-1,to));
  const r=rows[idx], total=Number(r.ending), goal=Number(r.required);
  let chosen;
  for(const x of el('calendar').querySelectorAll('button')){
    const on=idx===+x.dataset.index;
    x.setAttribute('aria-pressed',String(on));
    x.tabIndex=on?0:-1;
    if(on)chosen=x;
  }
  write('span',dateText(r.start)+' – '+dateText(r.end));
  write('picked',dateText(r.start)+' · '+dollars(total));
  el('prev').disabled=idx===0;
  el('next').disabled=idx===rows.length-1;
  write('ending',dollars(total));
  write('change',change(total-40000)+' vs cash');
  el('change').className=total>=40000?'positive':'negative';
  const pane=el('details');
  pane.replaceChildren();
  for(const [key,value] of [
    ['Average change / month',change((total-40000)/Number(r.horizon))],
    ['Months gaining $4,000',r.months_at_goal+' / '+r.horizon],
    ['Worst drop from a peak',Number(r.drawdown_pct).toFixed(2)+'%'],
    ['Modeled costs',dollars(r.fees)],
    ['Simulated sales',String(r.closed_sales)],
    [total>=goal?'Above target':'Below target',dollars(Math.abs(total-goal))]]){
    const dt=document.createElement('dt'),dd=document.createElement('dd');
    dt.textContent=key;dd.textContent=value;pane.append(dt,dd);
  }
  write('fragile',r.omitted_asset?
    'Without '+r.omitted_asset+', the biggest contributor, the same test ended at '+dollars(r.omitted_ending)+'. Its share stayed in cash.':
    'This start missed the target. The comparison without the best coin only applies to starts that reached it.');
  if(focus)chosen.focus();
}
function redraw(){
  const pick=new FormData(form);
  const strategy=pick.get('strategy'),monthsHeld=+pick.get('months'),cost=pick.get('rate');
  current=experiment.groups.find(g=>g.method===strategy&&g.horizon===monthsHeld);
  rows=experiment.rows.filter(r=>r.method===strategy&&Number(r.horizon)===monthsHeld&&r.cost===cost);
  const info=current.tiers[cost];
  const n=rows.length;
  write('goalName','Reached '+dollars(current.required,0));
  write('success',info.hits+' / '+n);
  const hits=current.paired_count+(current.paired_count===1?' start':' starts');
  write('goalDetail',hits+' at both cost levels');
  write('middle',dollars(info.median,0));
  write('medianDetail',change(info.median-40000)+' vs cash');
  write('losers',info.below_cash+' / '+n);
  write('worst','Lowest finish '+dollars(info.low,0));
  write('steady',info.hit_every_month+' / '+n);
  write('measure',strategy==='Hold'?'Includes gains and losses on unsold coins':'All coins sold at each month-end');
  write('range','First month of each '+monthsHeld+'-month simulation');
  write('timing','Of the '+current.eligible_from_2022+' starts from 2022 onward, '+rows.filter(r=>r.start>='2022-01'&&r.meets==='1').length+' reached '+dollars(current.required,0)+' at this cost. Each square starts with a fresh $40,000.');
  write('policy',strategy==='Hold'?
    'Buy BNB, BTC and ETH once. Each gets up to 10% of starting cash including fees. Leave the rest in cash. Sell all three at the end.':
    'Buy BNB, BTC and ETH with up to 10% of the available starting cash each month per coin. Sell all three at month-end, then resize from the new balance.');
  write('overlap',hits+' reached the ending target at both fee levels. All such periods included January and February 2021. Without the largest contributor, '+current.both_after_asset_omission+' still reached the target at both costs. Overlapping dates cannot tell you the probability of success.');
  const grid=el('calendar');grid.replaceChildren();
  function span(t,cls){
    const q=document.createElement('span');
    q.textContent=t;q.className=cls;q.setAttribute('aria-hidden','true');grid.append(q);
  }
  span('','year');
  months.forEach(t=>span(t[0],'label'));
  rows.forEach((r,i)=>{
    if(i%12===0)span(r.start.slice(0,4),'year');
    const b=document.createElement('button');
    b.className=r.meets==='1'?'hit':+r.ending<40000?'loss':'up';
    b.type='button';b.dataset.index=i;
    b.textContent=b.className==='hit'?'✓':b.className==='up'?'+':'−';
    const result=b.className==='hit'?'reached target':b.className==='up'?'gain below target':'loss';
    const description=labels[i%12]+' '+r.start.slice(0,4)+' · '+dollars(r.ending)+' · '+result;
    b.setAttribute('aria-label',description);b.title=description;
    b.addEventListener('click',()=>writeCase(i));
    grid.append(b);
  });
  writeCase(idx);
}
form.addEventListener('change',redraw);
el('recent').addEventListener('click',()=>writeCase(rows.length-1,true));
el('prev').addEventListener('click',()=>writeCase(idx-1));
el('next').addEventListener('click',()=>writeCase(idx+1));
el('calendar').addEventListener('keydown',e=>{
  const actions={ArrowRight:idx+1,ArrowLeft:idx-1,ArrowUp:idx-12,ArrowDown:idx+12,Home:0,End:rows.length-1};
  if(Object.prototype.hasOwnProperty.call(actions,e.key)){
    e.preventDefault();writeCase(actions[e.key],true);
  }
});
redraw();
