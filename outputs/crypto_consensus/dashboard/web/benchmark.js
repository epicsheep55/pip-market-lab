'use strict';
// Passive comparison. The single input affects only the illustrative calculation.
const FACTOR = 40000;
const numeric = Number.isFinite;
const recent = (stamp, now, tolerance) =>
  numeric(stamp) && stamp>0 && now-stamp>=-5 && now-stamp<=tolerance;

function comparison(trades){
  if(!Number.isInteger(trades)||trades<20||trades>1000)return null;
  const rate=Math.expm1(Math.log(FACTOR)/trades);
  return {account:100*rate, ticket:1000*rate, dollarsPerStartDollar:(FACTOR-1)/trades};
}

// Apply the Day Trader planner's long-side risk unit to the remaining
// cost basis. These dollar levels describe the lot before a partial sale.
function positionPlan(pos){
  if(!pos||pos.stale!==false||typeof pos.symbol!=='string'||!pos.symbol.trim()||
     !numeric(pos.cost)||pos.cost<=0||pos.cost>=1e70||
     !Number.isInteger(pos.tier)||pos.tier<0||pos.tier>2)return null;
  return {symbol:pos.symbol.slice(0,24),cost:pos.cost,risk:pos.cost*.15,stop:pos.cost*.85,
          target:pos.tier===2?null:pos.cost*(pos.tier===1?1.4:1.2),trailing:pos.tier>0};
}

function readBenchmark(data,now){
  const s=data?.status,mon=data?.supervisor,guard=data?.guardian,p=s?.portfolio;
  const none={mode:'Status unverified',note:'Current scanner data is unavailable. Check the local wallet window.'};
  if(!s||!mon||!guard||!p||s.paper!==false||s.mode!=='live'||p.execution!=='real'||
     !['watching','scanning'].includes(s.phase)||mon.state!=='running'||guard.state!=='running'||
     guard.linked!==true||!Number.isInteger(guard.pid)||guard.pid<=0||guard.pid!==mon.guardian_pid||
     !Number.isInteger(mon.pid)||mon.pid<=0||guard.supervisor_pid!==mon.pid||
     typeof s.run_id!=='string'||!s.run_id||s.run_id!==mon.run_id||!Number.isInteger(s.pid)||s.pid<=0||mon.worker_pid!==s.pid||
     !numeric(s.interval)||s.interval<=0||s.interval>=86400||
     new Set([s.pid,mon.pid,guard.pid]).size!==3||
     // Match the dashboard's guarded heartbeat checks before trusting a cached armed flag.
     !recent(mon.at,now,10)||mon.at>now||!recent(guard.at,now,10)||guard.at>now||
     !recent(s.at,now,Math.min(s.interval+65,375)))
    return none;
  const cleanCount=x=>Number.isSafeInteger(x)&&x>=0?x:null;
  const report={...none,at:s.at, reviews:cleanCount(s.totals?.scans),vetoes:cleanCount(s.totals?.vetoes),
                approvals:cleanCount(s.totals?.approved)};
  if(p.prior_budget||p.risk_unverified||p.budget!==10||s.limits?.budget!==10||
     !['fixed','balance_no_pause'].includes(p.risk_mode)||
     (p.risk_mode==='fixed' ? s.limits.floor!==8.5 || p.halt_policy==='no_pause' :
      s.limits.floor!==0 || p.halt_policy!=='no_pause'||p.halt_until!==0||p.protective_stops_active!==false))
    return report;
  if(p.funded!==true){
    if(p.wallet||p.authorized!==false||p.armed!==false||p.risk_mode!=='fixed')return report;
    return {...report,mode:'Watch only · Swaps off',
            note:'No funded session. Pip is scanning the market. The $10 limit is separate from a verified balance.'};
  }
  if(!numeric(s.limits.min_entry)||!numeric(s.limits.max_entry)||s.limits.min_entry<=0||
     s.limits.max_entry<s.limits.min_entry||s.limits.max_entry>1||
     typeof p.wallet!=='string'||!p.wallet||!numeric(p.capital)||p.capital<=0||p.capital>10||
     (p.risk_mode==='fixed'&&p.capital<8.5)||!numeric(p.realized)||!numeric(p.equity)||
     p.equity<0||!numeric(p.unrealized)||!Array.isArray(p.history)||!Array.isArray(p.stale)||
     p.history.length>256||!Array.isArray(p.positions)||p.positions.length>3||
     !numeric(p.external_debits_usd)||p.external_debits_usd<0||
     !numeric(p.trading_pnl)||Math.abs(p.equity+p.external_debits_usd-p.capital-p.trading_pnl)>1e-6||
     Math.abs(p.realized+p.unrealized-p.trading_pnl)>1e-6)return report;
  const allowed=new Set(['BUY','TAKE_PROFIT_1','TAKE_PROFIT_2','HARD_STOP','TRAILING_STOP']);
  if(p.history.some(f=>!allowed.has(f?.action)||typeof f.fill_id!=='string'||!f.fill_id||
       !numeric(f.pnl)||(f.action==='BUY'&&f.pnl!==0))||
     (p.history.length<256&&p.realized>p.history.reduce((sum,f)=>sum+f.pnl,0)+1e-6)||
     new Set(p.history.map(f=>f.fill_id)).size!==p.history.length)return report;
  if(p.pending!==false)return {...report,mode:'Receipt unverified',note:'An order may still settle. Check the local wallet.'};
  if(p.connected!==true||!recent(p.as_of,now,30)||p.stale.length||
     !p.positions.every(pos=>pos?.stale===false)){
    return {...report,mode:'Wallet data delayed',note:'Waiting for a fresh, complete account view. The wallet may be offline.'};
  }
  if(typeof p.armed!=='boolean'||typeof p.authorized!=='boolean'||typeof p.protective_stops_active!=='boolean'||
     (p.risk_mode==='fixed'&&!['freeze_all','protective_stops'].includes(p.halt_policy))||
     (p.armed&&!p.authorized)||!numeric(p.halt_until)||p.halt_until<0||
     (p.armed&&(p.halt_until>0||p.equity<s.limits.floor))||
     (p.protective_stops_active&&(!p.authorized||p.armed||p.halt_policy!=='protective_stops'||!p.halt_until)))
    return report;
  const multiple=1+p.realized/p.capital, plans=p.positions.map(positionPlan);
  if(!numeric(multiple)||plans.includes(null)||(plans.length&&!p.history.length))return report;
  const mode=p.armed?'Automatic swaps authorized':p.protective_stops_active?'Protective stops only':
    p.authorized?'Authorized · Check wallet':'Watch only · Swaps off';
  return {...report, mode, authorized:p.authorized, capital:p.capital,ceiling:s.limits.max_entry,asof:p.as_of, realized:p.realized,
          unrealized:p.unrealized,equity:p.equity,multiple,fills:p.history.length,plans,
          note:p.positions.length?'Realized results exclude changes in the value of open positions.':
          p.history.length?'Based on the local record of settled results, including recorded fees.':
          'No finalized swaps are listed. Fees on failed transactions can reduce the result.'};
}

// Every number below describes a saved quote, independent of account results.
function readObservations(data,now){
  const count=n=>Number.isSafeInteger(n)&&n>=0;
  const price=n=>numeric(n)&&n>=1e-20&&n<=1e10;
  if(!data||!numeric(now)||!recent(data.as_of,now,120)||typeof data.truncated!=='boolean'||
     ![data.reviews,data.qualified,data.followed].every(count)||
     data.followed>data.qualified||data.qualified>data.reviews||
     !Array.isArray(data.rows)||data.rows.length!==Math.min(8,data.qualified))return null;
  const rows=[],mints=new Set();
  let previous=data.as_of,followed=0,samples=0;
  for(const row of data.rows){
    if(!row||typeof row.symbol!=='string'||!/^[a-zA-Z0-9.$_-]{1,15}$/.test(row.symbol)||
       typeof row.mint!=='string'||!/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(row.mint)||mints.has(row.mint)||
       !numeric(row.at)||row.at<=0||row.at>previous||data.as_of-row.at>86400||!price(row.price)||
       !count(row.market_yes)||row.market_yes<7||row.market_yes>9||
       !count(row.yes)||row.yes<row.market_yes||row.yes>row.market_yes+3||!count(row.samples))return null;
    previous=row.at;
    mints.add(row.mint);
    const quote=q=>{
      if(!q||!price(q.price)||!numeric(q.seconds)||q.seconds<60||q.seconds>3600||
         row.at+q.seconds>data.as_of+1e-6||!numeric(q.change_pct))return null;
      const pct=(q.price-row.price)*100/row.price;
      if(Math.abs(pct-q.change_pct)>.0001)return null;
      return {seconds:q.seconds,price:q.price,change_pct:pct};
    };
    const first=quote(row.first),last=quote(row.last);
    if(row.samples){
      if(!first||!last||(row.samples===1?
         first.seconds!==last.seconds||first.price!==last.price:first.seconds>=last.seconds))return null;
      followed++;
      samples+=row.samples;
    }else if(row.first!==null||row.last!==null)return null;
    rows.push({symbol:row.symbol,mint:row.mint,at:row.at,price:row.price,yes:row.yes,
               market_yes:row.market_yes,samples:row.samples,first,last});
  }
  const hidden=data.followed-followed;
  if(hidden<0||hidden>data.qualified-rows.length||data.qualified+samples+hidden>data.reviews)return null;
  return {as_of:data.as_of,reviews:data.reviews,qualified:data.qualified,followed:data.followed,
          rows,truncated:data.truncated,...(data.roster==='strength-pool-v1'?{roster:data.roster}:{})};
}

function quoteChange(pct){
  if(pct===0)return '0%';
  if(Math.abs(pct)<.0001)return (pct>0?'Up':'Down')+' <0.0001%';
  if(pct< -99.9999)return 'Down >99.9999%';
  return (pct>0?'+':'')+pct.toLocaleString('en-US',{maximumFractionDigits:4,notation:Math.abs(pct)>=1e6?'scientific':'standard'})+'%';
}

function startBenchmark(){
  const $=key=>document.getElementById(key);
  const text=(key,value)=>{$(key).textContent=value;};
  const usd=value=>numeric(value)?value.toLocaleString('en-US',{style:'currency',currency:'USD',maximumFractionDigits:2}):'—';
  const clock=at=>new Date(at*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit',second:'2-digit'});
  const ratio=mult=>numeric(mult)?mult.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:4})+'×':'—';
  function drawPlans(plans){
    const box=$('openPlans');
    box.hidden=!plans?.length;
    $('remaining').replaceChildren();
    if(box.hidden)return;
    for(const plan of plans){
      const row=document.createElement('tr');
      const amount=n=>n.toLocaleString('en-US',{style:'currency',currency:'USD',maximumFractionDigits:5});
      for(const value of [plan.symbol,amount(plan.cost),amount(plan.risk),amount(plan.stop),
            plan.target===null?'None':amount(plan.target),plan.trailing?'On':'Off']){
        const cell=document.createElement('td');
        cell.textContent=value;
        row.appendChild(cell);
      }
      $('remaining').appendChild(row);
    }
  }
  let history=null,scannerCurrent=false;
  function updateObservationTime(){
    if(!history)return;
    $('obsTime').classList.toggle('delayed',!scannerCurrent);
    text('obsTime',(scannerCurrent?'Checked ':'No recent scan · History checked ')+clock(history.as_of));
  }
  function drawObservations(data){
    history=data;
    const team=data?.roster==='strength-pool-v1'?'Strength and pool stability':'Original strategy';
    text('obsStrategy',(data?team+' · ':'')+'Last 24 hours · The first review with at least 7 of 9 market votes and all required market checks. Only reviews from the same strategy are compared.');
    const list=$('obsRows');
    list.replaceChildren();
    $('obsLimit').hidden=!data?.truncated;
    $('obsEmpty').hidden=!!data?.rows.length;
    text('obsReviews',data?data.reviews.toLocaleString('en-US'):'—');
    text('obsQualified',data?data.qualified.toLocaleString('en-US'):'—');
    text('obsFollowed',data?data.followed.toLocaleString('en-US'):'—');
    if(!data){
      $('obsTime').classList.toggle('delayed',true);
      text('obsTime','History unavailable or stale');
      text('obsEmpty','Saved quotes could not be verified. Checking again in one minute.');
      return;
    }
    updateObservationTime();
    text('obsEmpty',data.reviews?'No recorded tokens passed the market screen.':'No verified reviews in the saved window.');
    const amount=n=>'$'+n.toLocaleString('en-US',{maximumSignificantDigits:6,notation:n<1e-7?'scientific':'standard'});
    const add=(parent,tag,name,label)=>{
      const el=document.createElement(tag);
      el.className=name;
      if(label!==undefined)el.textContent=label;
      parent.appendChild(el);
      return el;
    };
    for(const r of data.rows){
      const row=add(list,'div','obsRow');
      row.setAttribute('role','listitem');
      const token=add(row,'div','');
      add(token,'span','small',r.mint.slice(0,6)+'…'+r.mint.slice(-5)).title=r.mint;
      add(token,'b','',r.symbol);
      add(token,'span','small',r.market_yes+'/9 market · '+r.yes+'/12 total');
      const start=add(row,'div','');
      add(start,'span','small','Screen price · '+new Date(r.at*1000).toLocaleString([],{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}));
      add(start,'b','',amount(r.price));
      add(start,'span','small',r.samples.toLocaleString('en-US')+(r.samples===1?' later quote':' later quotes'));
      if(!r.samples){
        add(row,'div','missing',data.as_of-r.at<3600?'No later quote yet':'No quote in the 1–60 min window');
        continue;
      }
      for(const [label,q] of [['First',r.first],['Last',r.last]]){
        const cell=add(row,'div','');
        add(cell,'span','small',label+' · '+Number((q.seconds/60).toFixed(2))+' min');
        add(cell,'b',q.change_pct>0?'up':q.change_pct<0?'down':'',quoteChange(q.change_pct));
        add(cell,'span','small',amount(q.price));
      }
    }
  }
  let principal=8;
  function draw(v){
    scannerCurrent=!!v.at;
    if(history&&!recent(history.as_of,Date.now()/1000,120))drawObservations(null);
    else updateObservationTime();
    text('status',v.mode);
    $('status').classList.toggle('on',v.authorized===true);
    $('status').classList.toggle('uncertain',v.mode==='Receipt unverified'||
      v.mode==='Status unverified'||v.mode==='Wallet data delayed');
    text('asof',v.asof?'As of '+clock(v.asof):'No current balance');
    text('multiple',ratio(v.multiple));
    text('note',v.note);
    for(const k of ['capital','realized','unrealized','equity'])text(k,usd(v[k]));
    // Do not imply a gain or a loss when the displayed value rounds to zero.
    for(const key of ['multiple','realized','unrealized']){
      const n=v[key], base=key==='multiple'?1:0;
      const visible=numeric(n)&&(key==='multiple'?ratio(n)!==ratio(1):usd(Math.abs(n))!==usd(0));
      $(key).classList.toggle('up',visible&&n>base);
      $(key).classList.toggle('down',visible&&n<base);
    }
    for(const k of ['reviews','vetoes','approvals','fills'])text(k,numeric(v[k])?v[k].toLocaleString('en-US'):'—');
    text('time',v.at?'Scanned at '+clock(v.at):'No recent scan');
    text('example',numeric(v.capital)?'At the first funded value, the comparison is '+usd(FACTOR*v.capital)+'.':
         'An $8 start would need to reach $320,000. This is an illustration.');
    principal=numeric(v.capital)?v.capital:8;
    text('capLabel',numeric(v.capital)?'Original total entry cap':'Pip’s entry cap at an $8 start');
    text('ceiling',usd(numeric(v.ceiling)?v.ceiling:0.80));
    drawPlans(v.plans);
    update();
  }
  function update(){
    const n=Number($('rounds').value);
    const result=comparison(n);
    if(!result)return;
    text('count',n.toLocaleString('en-US'));
    text('growth',result.account.toFixed(2)+'%');
    text('ticketReturn',result.ticket.toFixed(2)+'%');
    text('average',usd(principal*result.dollarsPerStartDollar));
  }
  $('rounds').addEventListener('input',update);
  $('reset').addEventListener('click',()=>{$('rounds').value='105';update();});
  update();
  async function refresh(){
    let payload=null;
    try{
      const reply=await fetch('/api/status',{cache:'no-store',signal:AbortSignal.timeout(4000)});
      if(reply.ok)payload=await reply.json();
    }catch{}
    let view;
    try{view=readBenchmark(payload,Date.now()/1000);}catch{view=readBenchmark(null,0);}
    draw(view);
    setTimeout(refresh,5000);
  }
  async function refreshObservations(){
    let data=null;
    try{
      const reply=await fetch('/api/observations',{cache:'no-store',signal:AbortSignal.timeout(7000)});
      if(reply.ok)data=readObservations(await reply.json(),Date.now()/1000);
    }catch{}
    drawObservations(data);
    setTimeout(refreshObservations,60000);
  }
  refresh();
  refreshObservations();
}
if(typeof document!=='undefined')startBenchmark();
if(typeof module!=='undefined')module.exports={readBenchmark,comparison,positionPlan,readObservations,quoteChange};
