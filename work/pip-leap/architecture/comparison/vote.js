(()=>{
'use strict';
const $=id=>document.getElementById(id), D=JSON.parse($('payload').textContent);
const keys={
'10vs9':['10 vs 9 votes','Use the busiest exact 10 in each category and the busiest cleared 9 using the same quote currency. A missing peer stays missing.'],
'10vs9Nearest':['10 vs 9 · similar turnover','Keep the same exact 10. Compare it with the cleared 9 that is closest in turnover on a ratio scale.'],
'11vs9':['11 vs 9 votes','Use the busiest exact 11 and the busiest cleared 9 using the same category and quote currency.'],
'12vs9':['12 vs 9 votes','Use the busiest exact 12 and the busiest cleared 9 using the same category and quote currency.'],
rank:['Leader vs passing group','Compare the highest score, with turnover breaking ties, against all passing peers including itself. A one-coin group has zero difference.'],
multiRank:['Leader vs multiple passes','Use the passing-group comparison only if at least two coins passed in that category and quote currency.'],
random:['Leader vs random pick','One fixed-seed draw from all cleared names in the same category and currency. It can choose the leader. Missing picks stay missing.'],
clearedMean:['Leader vs cleared group','Compare to the mean of every cleared name including the leader, requiring a later bid for everyone.'],
cash:['Leader vs cash','Pick the highest-scoring passing coin per category. Higher turnover breaks ties. Compare with no purchase and zero interest.'],
score10:['10 votes vs cash','Pick the busiest eligible coin with exactly ten YES votes per category. Compare with no purchase.'],
score11:['11 votes vs cash','Pick the busiest eligible coin with exactly eleven YES votes per category. Compare with no purchase.'],
score12:['12 votes vs cash','Pick the busiest eligible coin with all twelve YES votes per category. Compare with no purchase.']
};
function coins(){
 const roles=['Market','Liquidity','Turnover','Activity','Direction','Range','VWAP','Stretch','Bid','Ask','5 min','15 min'];
 const index=new Map();
 for(const record of D.observed){
  const [symbol]=record;
  if(!index.has(symbol))index.set(symbol,[]);
  index.get(symbol).push(record)
 }
 if(!index.size){$('coinForm').hidden=true;$('coinData').hidden=true;$('noCoin').hidden=false;return}
 const options=[...index.keys()].sort();
 const ticker=$('ticker'),time=$('coinTime');
 for(const name of options)mk(ticker,'option',name).value=name;
 ticker.value=options.includes('TAOUSDT')?'TAOUSDT':options[0];
 const date=x=>new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Jerusalem',day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(x));
 function display(){
  const [symbol,i,count,mask,ask,bid,minUnit,q,entry,exit,team]=index.get(ticker.value)[Number(time.value)];
  const when=Number(time.value)+1, times=index.get(symbol).length;
  $('votes').replaceChildren();
  for(const [j,role] of roles.entries()){
   const yes=mask[j]==='1',label=mk($('votes'),'span',role,yes?'good':'bad');
   mk(label,'small',yes?'YES':'NO')
  }
  const top=D.rows.some(z=>z.comparison==='cash'&&z.asset===symbol&&z.slot===i);
  set('ballot',teamTitle(team)+' · '+count+'/12 · '+(count<10?'Below 10':top?'Category leader':'Passed, outside the lead')+' · '+when+' of '+times+' readings');
  const g=number(bid)?100*(bid/ask-1):null;
  const a=number(bid)?100*(.998*bid/ask-1):null;
  const num=x=>Number(x).toLocaleString('en-US',{maximumSignificantDigits:14});
  const stamp=x=>new Intl.DateTimeFormat('en-GB',{hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23',timeZone:'Asia/Jerusalem'}).format(new Date(x*1000));
  grid('priceFacts',[['Starting ask · '+stamp(entry),num(ask)+' '+q],
    [number(exit)?'Later bid · '+stamp(exit):'Later bid',number(bid)?num(bid)+' '+q:'Unavailable'],
    ['Before the allowance',fmt(g),tone(g)],['After 0.20% on the sale',fmt(a),tone(a)],
    ['Published order minimum',number(minUnit)?num(minUnit)+' '+q:'Unknown',number(minUnit)&&minUnit>.82?'warn':'']]);
  const reason=!number(minUnit)?'The order minimum was unknown.':minUnit>.82?'The '+num(minUnit)+' '+q+' minimum was above Pip’s $0.82 cap.':'The displayed minimum fit the example size. That alone cannot confirm a fill or resale.';
  set('coinSteps',reason+' The public spot scanner cannot send an order. The Solana wallet uses a separate process and market.');
  $('jump').onclick=()=>{
   slot=i;
   if(top||count>=10){kind=top?'cash':'score'+count;$('kind').value=kind}
   draw();$('clock').scrollIntoView()
  }
 }
 function times(){
  time.replaceChildren();
  index.get(ticker.value).forEach(([,i,n],j)=>{
   const cutoff=new Date(D.reads[2*i].cutoff.replace(' ','T')+'Z');mk(time,'option',date(cutoff)+' · '+n+'/12').value=String(j)
  });display()
 }
 ticker.onchange=times;time.onchange=display;times()
}
const summaries=Object.fromEntries(D.results.compared.map(s=>[s.comparison,s])), extra=Object.fromEntries(D.extra.studies.map(s=>[s.arm,s]));
const n=D.results.slots, cash=summaries.cash, focus=summaries['10vs9'];
const set=(id,s)=>{$(id).textContent=s};
const mk=(p,t,s,c)=>{const el=document.createElement(t);p.append(el);if(s!==null)el.textContent=s;if(c)el.className=c;return el};
const grid=(id,v)=>{const p=$(id);p.replaceChildren();for(const [name,s,c] of v){const row=mk(p,'div',null,'metric');mk(row,'span',name);mk(row,'b',s,c)}};
const number=x=>Number.isFinite(x), tone=x=>!number(x)||x===0?'':x>0?'up':'down';
const fmt=(x,u='%',d=3)=>!number(x)?'Unavailable':(x>0?'+':x<0?'−':'')+(x!==0&&Math.abs(x)<10**(-d)?Math.abs(x).toPrecision(2):Math.abs(x).toFixed(d))+u;
const qty=x=>Number(x).toLocaleString('en-US');
const teamTitle=x=>x==='ai'?'AI':x==='defi'?'DeFi':x.charAt(0).toUpperCase()+x.slice(1);
const shown=k=>extra[k].relative?' pp':'%';
const status={priced:'Priced',missing_peer:'Missing control bid',missing_both:'Missing both bids',missing_leader:'Missing focal bid',no_peer:'No eligible peer'};
function table(id,head,rows){
 const t=$(id);t.replaceChildren();if(!rows.length)return;
 t.setAttribute('role','table');
 for(const [i,line] of [head,...rows].entries()){
  const r=mk(t,'div',null,'tr'+(i===0?' head':''));r.setAttribute('role','row');r.style.setProperty('--n',line.length);
  for(const [j,c] of line.entries()){
   const [s,note,color]=Array.isArray(c)?c:[c];
   const v=mk(r,'div',s,'td '+(color||''));v.dataset.col=head[j];v.setAttribute('role',i?'cell':'columnheader');
   if(note)mk(v,'small',note)
  }
 }
}
function card(name,value,note,c){
 const a=mk($('summary'),'div',null,'card');mk(a,'span',name);mk(a,'b',value,c);mk(a,'small',note)
}
let kind='10vs9',slot=0;
function headlines(){
 $('test').hidden=!D.test;
 set('stamp',D.day+' · Public spot prices');
 set('recordsCount',D.results.received+' / '+D.results.observations);
 set('answer',(!number(focus.net)?'We have no priced 10-versus-9 match.':focus.net===0?'The two scores tied on average.':'Coins scoring 10/12 averaged '+fmt(Math.abs(focus.net),'',3).replace('+','')+' percentage points '+(focus.net>0?'ahead of':'behind')+' coins scoring 9/12 on matched starts.')+' '+(number(cash.net)?'The top picks '+(cash.net>0?'beat':cash.net<0?'trailed':'tied')+' cash on average after the modeled deduction.':'We could not measure the top picks against cash.')+' These observations never entered the wallet.');
 card('10 vs 9',fmt(focus.net,' pp'),focus.starts+' of '+n+(n===1?' start priced':' starts priced'),tone(focus.net));
 card('Leader vs cash',fmt(cash.net),cash.paired+' priced signals',tone(cash.net));
 card('Above cash',cash.paired?cash.above+' / '+cash.paired:'Unavailable','After one 0.20% deduction');
 card('Minimum fits $0.82',cash.selected?(cash.purchase.possible||0)+' / '+cash.selected:'No picks','Published entry minimum only');
 for(const [k,[title]]of Object.entries(keys)){const o=mk($('kind'),'option',title);o.value=k}
 set('duration',n+(n===1?' scheduled start':' scheduled starts'));set('tz','Israel time · UTC+2')
}
function draw(){
 const s=summaries[kind], info=extra[kind],unit=shown(kind),both=info.relative;
 set('rule',keys[kind][1]);set('big',fmt(s.net,unit));$('big').className=tone(s.net);
 set('unit',both?'Average difference in percentage points':'Average return after costs');
 const row=(label,v)=>[label,fmt(v,unit),tone(v)];
 grid('split',[row('Before the allowance',s.before),row('With 0.50% deducted',s.stress),
  row('Starts 1–30',s.first),row('Starts 31–60',s.second),row('Without best start',s.drop_best)]);
 set('meaning',both?'A positive gap means the first pick did better. Both coins can still lose money. Each pair uses the same quote currency.':'A positive return means the later bid covered the starting ask and the illustrated selling cost.');
 const estimate=s.wave3&&s.wave6;
 set('quality',!estimate?'Insufficient coverage':
  Math.min(s.wave3.low,s.wave6.low)>0?'Both ranges above zero':
  Math.max(s.wave3.high,s.wave6.high)<0?'Both ranges below zero':'Direction uncertain');
 const range=v=>v?fmt(v.low,unit)+' to '+fmt(v.high,unit):'Unavailable';
 grid('coverage',[
  [both?'With control / selected':'Selected',both?s.peers+' / '+s.selected:String(s.selected)],
  ['Priced / with initial matches',s.paired+' / '+s.peers],
  ['Priced starts',s.starts+' / '+n],['Distinct focal pairs',s.assets],
  ['Positive starts',s.starts?s.above_starts+' / '+s.starts:'Unavailable'],
  ...(kind==='random'?[['Same coin selected',s.priced_self_draws+' / '+s.paired]]:[]),
  ['Three-start blocks',range(s.wave3)],['Six-start blocks',range(s.wave6)]]);
 set('confidence',estimate?'Central 95% ranges from resampling consecutive starts. Related prices and one short sample limit what these ranges can tell us.':
  'A range needs all 60 slots in the study, 20 priced starts, 10 distinct focal pairs and at least 9,900 usable draws in each resampling test.');
 const a=info.attrition;
 set('lostArm',keys[kind][0]);grid('lost',[
  ['Starts with initial matches',a.planned_starts+' / '+n],
  ['Selections missing a peer',a.skipped_peer],
  ['Missing exits or comparisons',a.planned_pairs-a.priced_pairs+' / '+a.planned_pairs],
  ['Weight of missing exits',number(a.unknown_weight)?(100*a.unknown_weight).toFixed(2)+'%':'Unavailable']]);
 const caution=!a.priced_pairs?'There are no priced comparisons here.':
  !a.unknown_weight?'Every selection with a control at the start had a later price. There is no missing-exit adjustment to make.':
  'If all planned comparisons were included, the missing ones would need a weighted average of '+fmt(a.required_missing,unit)+' for the total to break even. The examples below show the resulting average.';
 set('missingDetail',caution);
 grid('bias',a.unknown_weight&&a.priced_pairs?[-5,-1,1,5].map(g=>['If missing average '+fmt(g,unit,0),fmt(a.scenarios[g],unit)]):[]);
 const cells=$('tiles');cells.replaceChildren();
 for(let i=0;i<n;i++){
   const x=s.outcomes[i],items=D.rows.filter(r=>r.slot===i&&r.comparison===kind);
   const label=number(x)?(x>0?'good':x<0?'bad':'flat'):items.length||D.reads[2*i].status!=='ready'?'gap':'';
   const txt=number(x)?fmt(x,unit):label==='gap'?'Missing price, data or peer':'No qualifying selection';
   const b=mk(cells,'button',String(i+1),'cell '+label);b.type='button';b.title='Start '+(i+1)+' · '+txt;b.setAttribute('aria-label',b.title);b.onclick=()=>{slot=i;inspect()};
 }
 inspect()
}
function inspect(){
 const time=D.reads[2*slot].cutoff, date=new Date(time.replace(' ','T')+'Z');
 const local=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Jerusalem',day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(date);
 set('at',local+' · Start '+(slot+1)+' / '+n);
 $('previous').disabled=!slot;$('next').disabled=slot>=n-1;
 Array.from($('tiles').children).forEach((b,i)=>b.setAttribute('aria-pressed',String(i===slot)));
 const r=D.rows.filter(x=>x.slot===slot&&x.comparison===kind);
 const q=D.trace.filter(t=>t.slot===slot);
 const s=summaries[kind];
 const x=s.outcomes[slot];
 set('reading',time.slice(11,16)+' UTC · '+(number(x)?fmt(x,shown(kind))+' across '+r.filter(y=>y.status==='priced').length+' priced':r.length?'No matched outcome':D.reads[2*slot].status==='ready'?'No qualifying selection':'Starting packet unavailable'));
 const g=$('slotTable');g.replaceChildren();
 if(!r.length)mk(g,'p','Open category coverage below to see what cleared the checks.','blank');
 else {
  const gross=extra[kind].relative;
  const columns=['Category','Pick','Pick return',...(gross?['Control','Control return']:[]),'Minimum',gross?'Gap':'Result'];
  function out(y){return [fmt(y),'',tone(y)]}
  table('slotTable',columns,r.map(z=>{
   const ref=z.status==='no_peer'?'No peer':z.count===1?z.peers:z.count+' coins';
   const min=number(z.minimum)?String(z.minimum)+' '+z.quote:'Unknown';
   return [teamTitle(z.category),[z.asset,z.yes+'/12'],out(z.focal_net),...(gross?[[ref,z.self_draw?'Same draw':''],out(z.reference_net)]:[]),
     [min,z.entry_gate==='too_high'?'Above cap':z.entry_gate==='possible'?'Size check only':''],
     z.status==='priced'?[fmt(z.net,shown(kind)),'',tone(z.net)]:[status[z.status],'','warn']]
  }))
 }
 const textKeys={age:'stale',veto:'risk blocked',pending:'waiting',team_error:'team error',missing_packet:'packet unavailable',outside_followup:'outside time',ambiguous:'ambiguous',invalid:'invalid'};
 const excluded=counts=>Object.entries(counts).map(([k,m])=>m+' '+(textKeys[k]||k)).join(', ')||'—';
 table('fullCoverage',['Team','Cleared','Exact 9','Passed','Later quotes','Entry exclusions','Later exclusions'],q.map(t=>[teamTitle(t.team),t.cleared,t.nines,t.passing,t.marks,excluded(t.entry_exclusions),excluded(t.later_exclusions)]));
 set('coverageExtra','Packet and team errors describe a missing source. Row exclusions count individual coins. Cleared requires both risk checks and a complete ballot. Later quotes do not require another passed vote.')
}
function fixed(){
 const c=extra.cash.costs,p=cash.purchase,r=cash.resale;
 if(c){
  grid('parts',[['Bid movement',fmt(c.move),tone(c.move)],['Spread effect',fmt(-c.spread_effect,' pp'),tone(-c.spread_effect)],
   ['Sale allowance effect',fmt(-c.allowance,' pp'),'down'],['After both',fmt(c.net),tone(c.net)]]);
  set('hurdle',!number(c.zero_cost_sale_pct)?'Break-even cost unavailable.':c.zero_cost_sale_pct<0?
    'Even a free sale would have left a loss at these bid and ask prices.':
    'The estimated average would break even with a uniform '+fmt(c.zero_cost_sale_pct,'%',4).replace('+','')+' deduction on each sale. Actual selling costs can differ by asset.')
 }else set('hurdle','No priced selections for this calculation.');
 grid('afford',[['Signals selected',cash.selected],['Minimum above $0.82',p.too_high||0],['Unknown minimum',p.unknown||0],
  ['Fit after a 15% decline and allowance',r.possible||0]]);
 const j=D.extra.prices;
 set('reuse',qty(j.repeated_symbols)+' repeated cleared symbols in adjacent starts. Of '+qty(j.eligible)+' comparable source times, '+qty(j.identical_times)+' were reused and '+qty(j.disputed)+' of those had conflicting bids. Different times can still reflect the same market movement.');
 for(const [c,label] of [['good','Positive'],['bad','Negative'],['flat','Tie'],['gap','Missing peer or data'],['','No pick']]){
  const item=mk($('legend'),'span',null);mk(item,'i',null,c||'cell');item.append(label)
 }
 table('all',['Comparison','Priced starts','Distinct focal pairs','Net average','Without best','Higher cost'],Object.keys(keys).map(k=>{
  const s=summaries[k],u=shown(k);
  return [keys[k][0],s.starts+' / '+n,s.assets,[fmt(s.net,u),'',tone(s.net)],fmt(s.drop_best,u),fmt(s.stress,u)]}));
 for(const [name,path] of D.links){const a=mk($('files'),'a',name,'file');a.href=path;mk(a,'small',path.split('.').at(-1).toUpperCase()+' ↗')}
}
$('kind').onchange=()=>{kind=$('kind').value;draw()};
$('previous').onclick=()=>{if(slot){slot--;inspect()}};
$('next').onclick=()=>{if(slot<n-1){slot++;inspect()}};
headlines();fixed();draw();coins()
})();
