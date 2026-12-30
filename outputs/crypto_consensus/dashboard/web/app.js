'use strict';
const $ = id => document.getElementById(id);
const paths = {
dashboard:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  robot:'M6 6h12a3 3 0 0 1 3 3v8a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3V9a3 3 0 0 1 3-3ZM12 6V3m-1 0h2M9 12v2m6-2v2M1 12v3m22-3v3',
  history:'M3 11a9 9 0 1 1 2 7M3 5v6h6m3-3v5l3 2',
  spark:'M10 4q.7 7.3 8 8-7.3.7-8 8-.7-7.3-8-8 7.3-.7 8-8Zm9-2v5m-2.5-2.5h5M19 17v4m-2-2h4',
  team:'M15 20v-2c0-2.5-2-4-5-4H7c-3 0-5 1.5-5 4v2M12 7.5a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0ZM16 4a3.5 3.5 0 0 1 0 7m2 3c2 0 4 1.6 4 4v2',
  stop:'M8 3h8l5 5v8l-5 5H8l-5-5V8zM12 8v5m0 3v.2',
  WHALE_TRACKER:'M4 7V6a2 2 0 0 1 2-2h11v3M3 9a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2ZM21 11h-5a2.5 2.5 0 0 0 0 5h5m-4-2.5h.2',
  DEV_WATCHER:'m8 7-5 5 5 5m8-10 5 5-5 5M14 4l-4 16',
  X_SENTIMENT:'M3 4h5L21 20h-5zM20 4l-7.1 7M11 13l-7 7',
  VOLUME_ANALYST:'M3 18v-5m6 5V5m6 13V9m6 9v-7',
  LIQUIDITY_WARDEN:'M12 3C8 9 5 11 5 15a7 7 0 1 0 14 0c0-4-3-6-7-12ZM9 15q0 2 2 2.5',
  TG_SCANNER:'m3 10 18-7-4 18-6-5-3 2v-5l9-6-7 7',
  MIGRATION:'M3 8h17l-4-4m4 12H3l4 4',
  POSITION_SIZER:'M4 6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2ZM4 10h16M8 14h.2M12 14h.2M8 17h.2M12 17h.2M16 14v3',
  SNIPER_EXEC:'M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0ZM2 12h5m10 0h5M12 2v5m0 10v5m0-10h.01',
  EXIT_MANAGER:'M11 4H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h6M9 12h12m-4-4 4 4-4 4',
  MACRO_CHIEF:'m12 3 9 4v5c0 4-5 8-9 10-4-2-9-6-9-10V7ZM12 9v4m0 3v.1',
  stability:'M3 7h18M3 12h18M3 17h18M5 5v4m14 1v4m-9 1v4',

  research:'M16 16l5 5M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0',
  scanning:'M3 8V4a1 1 0 0 1 1-1h4m8 0h4a1 1 0 0 1 1 1v4m0 8v4a1 1 0 0 1-1 1h-4m-8 0H4a1 1 0 0 1-1-1v-4M4 12h16',
  execution:'m14 2-10 12h7l-1 8 10-12h-7z',
  shield:'M12 2l8 3v6c0 6-5 9-8 11-3-2-8-5-8-11V5zM9 12l2 2 4-5',
  external:'M7 17 18 6M8 6h10v10',
  pulse:'M2 12h5l3-8 4 16 3-8h5',
  settings:'M3 6h8m4 0h6M3 18h2m4 0h12M3 12h13m4 0h1M15 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0m-6 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0m11-6a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  right:'m9 6 6 6-6 6',up:'M12 20V4m-7 7 7-7 7 7',info:'M12 11v5m0-9v.5M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0',
  close:'M6 6l12 12M6 18 18 6',chart:'M3 17l6-6 4 4 8-9m-6 0h6v6'
};
const icon=(name,n=16)=>'<svg aria-hidden="true" width="'+n+'" height="'+n+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="'+paths[name]+'"/></svg>';
document.querySelectorAll('[data-icon]').forEach(el=>{const k=el.dataset.icon;el.innerHTML=icon(k,k==='info'?14:k==='right'?15:19)});
const esc=s=>String(s??'').replace(/[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]/g,'').replace(/[&<>"']/g,k=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[k]));
const num=n=>typeof n==='number'&&Number.isFinite(n);
const usd=n=>num(n)?n.toLocaleString('en-US',{style:'currency',currency:'USD',minimumFractionDigits:2,maximumFractionDigits:2}):'—';
const usdc=n=>num(n)?n.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:6}):'—';
const signed=n=>num(n)?(n<0?'−':'+')+usd(Math.abs(n)):'—';
const price=n=>num(n)&&n>0&&n<1?'$'+Number(n.toPrecision(5)).toString():usd(n);
const pct=n=>num(n)?(n>0?'+':'')+n.toFixed(2)+'%':'—';
const tint=n=>n<0?'neg':'pos';
const when=(at,seconds=false)=>at?new Date(at*1000).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit',...(seconds?{second:'2-digit'}:{})}):'—';
const day=at=>at?new Date(at*1000).toLocaleDateString([],{month:'short',day:'numeric'}):'—';
const age=t=>Math.round(Date.now()/1000-t);
// Groups describe the work. Risk Gate is in Execution and still casts a market vote.
const teams=['research','scanning','execution'];
const labels={
  WHALE_TRACKER:'Smart Money',DEV_WATCHER:'Dev Check',RUG_GUARD:'Rug Filter',X_SENTIMENT:'X Sentiment',
  VOLUME_ANALYST:'Volume Flow',LIQUIDITY_WARDEN:'Liq Hunter',TG_SCANNER:'TG Scanner',MIGRATION:'Migration',
  POSITION_SIZER:'Size Calc',SNIPER_EXEC:'Sniper',EXIT_MANAGER:'Exit Manager',MACRO_CHIEF:'Risk Gate'
};
const oldLabels={SCOUT:'Scout',WHALE_TRACKER:'Whale tracker',RUG_GUARD:'Rug Guard',LIQUIDITY_WARDEN:'Liquidity warden',DEV_WATCHER:'Developer watch',SOCIAL_SENTIMENT:'Social sentiment',VOLUME_ANALYST:'Volume analyst',TECH_SETUP:'Technical setup',MACRO_CHIEF:'Macro Chief',POSITION_SIZER:'Position sizer',SNIPER_EXEC:'Execution',EXIT_MANAGER:'Exit manager'};
const vetoRoles=['RUG_GUARD','MACRO_CHIEF'],walletRoles=['POSITION_SIZER','SNIPER_EXEC','EXIT_MANAGER'];
const strengthRoster='strength-pool-v1';
const strengthLabels={...labels,X_SENTIMENT:'Price strength',TG_SCANNER:'Pool stability',DEV_WATCHER:'Holder stability'};
const strengthRequired=[...vetoRoles,...walletRoles,'MIGRATION','LIQUIDITY_WARDEN','DEV_WATCHER'];
const strengthRule='Entry needs 10 of 12 YES votes. Holder stability, Migration, Liq Hunter, Size Calc, Sniper, Exit Manager, Rug Filter and Risk Gate must all pass. An issuer warning blocks entry.';
const strengthScreen='At least seven of nine market votes must pass, including Holder stability, Migration, Liq Hunter, Rug Filter and Risk Gate. All three wallet checks must also pass for entry.';
const usesStrength=(s=statusData)=>s?.roster===strengthRoster;
const sameStrategy=(row,s=statusData)=>usesStrength(row)===usesStrength(s);
const strategyName=s=>usesStrength(s)?'Strength and pool stability':'Original strategy';
const failedRequired=s=>s.votes.filter(v=>strengthRequired.includes(v.agent)&&v.vote==='NO').map(v=>v.agent);
const legacy=s=>s?.legacy_roles===true||s?.votes?.some(v=>['SCOUT','TECH_SETUP','SOCIAL_SENTIMENT'].includes(v.agent));
const roleLabel=(name,s)=>{
  const table=legacy(s)?oldLabels:usesStrength(s)?strengthLabels:labels;
  if(!Object.hasOwn(table,name))return 'Unknown role';
  return statusData.role_labels?.[name]===table[name]?statusData.role_labels[name]:table[name];
};
const purpose={
  WHALE_TRACKER:'Checks accumulation across independent large buyers.',
  DEV_WATCHER:'Checks the creator’s launches and sales for signs of dumping.',
  RUG_GUARD:'Checks mint and freeze authority, holder concentration and contract risk.',
  X_SENTIMENT:'Checks original X mentions, independent authors and repeated posts.',
  VOLUME_ANALYST:'Compares current volume with this pool’s history and checks trading activity.',
  LIQUIDITY_WARDEN:'Checks pool depth, age, locked liquidity and price impact.',
  TG_SCANNER:'Checks original Telegram activity separately from forwarded or copied posts.',
  MIGRATION:'Looks for a completed migration and the matching active pool.',
  POSITION_SIZER:'Checks available cash, equity limits and open positions.',
  SNIPER_EXEC:'Checks the entry chart, route and costs. The signer verifies the final order.',
  EXIT_MANAGER:'Evaluates exit costs and the planned stop and profit rules.',
  MACRO_CHIEF:'Checks BTC and SOL market conditions, volatility and account risk.'
};
let statusData={},supervisor={},guardian={},market={},historyRows=[],currentView='overview',currentLog='scans',currentMarket='SOL',hours=24,hasConnection=false,lastCycle=null,lastFill='',pending=false,conversationStarted=false,chartSeries=[];
const book=()=>statusData.portfolio||{};
// Read the profile from the validated account snapshot. No browser control can select a mode.
const fixed=Object.freeze({budget:10,floor:8.50,min_entry:.50,max_entry:1});
const ceiling=usd(fixed.budget),floor=usd(fixed.floor);
const priorBudget=()=>book().prior_budget===true||(Object.hasOwn(book(),'budget')&&book().budget!==fixed.budget)||
  (num(book().capital)&&book().capital>fixed.budget);
function riskLimits(){
  const p=book(),r=statusData.limits;
  if(statusData.paper!==false||!r||p.risk_unverified||priorBudget()||r.budget!==fixed.budget)return null;
  if(p.risk_mode==='fixed'){
    if(p.wallet&&p.funded===true&&Object.hasOwn(p,'capital')&&(!num(p.capital)||p.capital<fixed.floor))return null;
    return p.halt_policy!=='no_pause'&&Object.keys(fixed).every(k=>r[k]===fixed[k])?r:null;
  }
  if(p.risk_mode!=='balance_no_pause'||r.floor!==0||p.budget!==fixed.budget||p.funded!==true||
     !num(p.capital)||p.capital<=0||p.capital>fixed.budget||
     (Object.hasOwn(p,'halt_policy')&&p.halt_policy!=='no_pause')||
     (Object.hasOwn(p,'halt_until')&&p.halt_until!==0)||
     (Object.hasOwn(p,'protective_stops_active')&&p.protective_stops_active!==false))return null;
  // Exact rounding is performed on the server using the original decimal principal.
  const lo=r.min_entry,hi=r.max_entry;
  if(!num(lo)||!num(hi)||lo<=0||hi<lo||hi>fixed.max_entry||
     lo!==Math.round(lo*100)/100||hi!==Math.round(hi*100)/100||
     lo<p.capital*.05-1e-9||lo>p.capital*.05+.010000001||
     hi>p.capital*.10+1e-9||hi<p.capital*.10-.010000001)return null;
  return r;
}
const noPause=()=>riskLimits()?.floor===0;
const awaitingProfile=()=>riskLimits()?.floor===fixed.floor&&book().funded!==true&&
  !book().authorized&&!book().armed&&!book().pending&&!book().halt_until;
const invalidRisk=()=>Boolean(statusData.portfolio&&!riskLimits());
const lossWarning='No account-wide drawdown pause. The entire wallet can be lost.';
const unverifiedRisk='Risk profile unverified. Check the local signer.';
function capAtMark(){
  const p=book(),r=riskLimits(),cap=p.entry_cap;
  return r&&p.funded===true&&p.wallet&&num(cap)&&cap>=0&&cap<=r.max_entry&&num(p.equity)&&cap<=p.equity*.1+1e-9?cap:null;
}
function ticket(current=false){
  const r=riskLimits();
  if(!r)return '—';
  if(awaitingProfile())return '10% max';
  const cap=current&&noPause()?capAtMark():r.max_entry;
  if(!num(cap))return '—';
  return cap<r.min_entry?'Below minimum':usd(r.min_entry)+'–'+usd(cap);
}
const costWarning='Fees and token account rent can leave too little room for even the smallest entry.';
const assetRule='Pip requires native USDC on Solana. USDT is a different asset and cannot fund entries.';
const totals=()=>statusData.totals||{};
const proxy=s=>statusData.sources?.[s]==='Binance USDC';
const marketPrice=(sym,n)=>proxy(sym)&&num(n)?n.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2})+' USDC':usd(n);
const noExits=()=>Boolean(book().positions?.length&&!book().authorized);
const voteLimit='Without an active entry session, Size Calc, Sniper and Exit Manager vote NO. That leaves at most <b>9 of 12</b> YES votes. Entry needs ten, including Rug Filter and Risk Gate.';
const scans=()=>riskLimits()?(statusData.scans||[]).filter(s=>s.source==='live'&&sameStrategy(s)):[];
const fresh=(t,seconds=30)=>num(t)&&t>0&&Date.now()/1000-t<=seconds&&Date.now()/1000-t>=-5;
const guarded=()=>Object.hasOwn(supervisor,'guardian_pid')||Object.hasOwn(supervisor,'guardian_id');
const currentPulse=t=>fresh(t,10)&&t<=Date.now()/1000;
const guardianLive=()=>hasConnection&&guardian.state==='running'&&currentPulse(guardian.at);
const guardianLinked=()=>guardianLive()&&guardian.linked===true&&guardian.pid===supervisor.guardian_pid&&guardian.supervisor_pid===supervisor.pid;
const supervisorLive=()=>hasConnection&&supervisor.state==='running'&&(guarded()?currentPulse(supervisor.at):fresh(supervisor.at));
function currentScan(){
  const interval=Object.hasOwn(statusData,'interval')?statusData.interval:60;
  return num(interval)&&interval>0&&interval<86400&&fresh(statusData.at,interval+65)&&!['stopped','error'].includes(statusData.phase);
}
function nextScanTarget(){
  const {next_scan_at:next,at,interval}=statusData;
  return num(at)&&at>0&&num(next)&&next>=at&&next<=at+(num(interval)?interval:60)+5?next:null;
}
function scanIntervalLabel(){
  return (statusData.interval||60)+(nextScanTarget()===null?'s after each batch':'s target between starts');
}
function secondsUntilScan(){
  const target=nextScanTarget()??(statusData.at+(statusData.interval||60));
  return Math.max(0,Math.round(target-Date.now()/1000));
}
const connected=()=>supervisorLive()&&typeof statusData.run_id==='string'&&statusData.run_id.length>0&&statusData.run_id===supervisor.run_id&&Number.isInteger(statusData.pid)&&statusData.pid>0&&supervisor.worker_pid===statusData.pid&&(!guarded()||guardianLinked());
const tokenName=s=>'$'+esc(String(s.symbol||'Unknown').replace(/^\$/,''));
const stopsPolicy=()=>riskLimits()?.floor===fixed.floor&&book().halt_policy==='protective_stops';
const stoppedForLoss=()=>riskLimits()?.floor===fixed.floor&&num(book().halt_until)&&book().halt_until>0;
const belowFloor=()=>riskLimits()?.floor===fixed.floor&&book().funded===true&&num(book().equity)&&book().equity<fixed.floor;
const balanceFresh=()=>Boolean(riskLimits())&&connected()&&currentScan()&&book().connected===true&&fresh(book().as_of);
const sessionFresh=()=>balanceFresh()&&book().authorized===true;
function strategyMatches(){
  return usesStrength()?book().entry_strategy===strengthRoster&&book().authorized===true&&book().funded===true:
    book().entry_strategy!==strengthRoster;
}
function strategyLabel(){
  if(!hasConnection||!currentScan()||!connected())return 'Voting strategy unverified';
  if(!strategyMatches()||usesStrength()&&!sessionFresh())return 'Voting strategy · Verify session';
  return 'Voting · '+strategyName(statusData);
}
const protective=()=>stoppedForLoss()&&stopsPolicy()&&sessionFresh()&&book().funded===true&&book().armed===false&&book().pending===false&&book().protective_stops_active===true;
function profileName(){
  if(!riskLimits())return 'Risk profile unverified';
  if(awaitingProfile())return 'Net balance or fixed · Set locally';
  const prefix=book().wallet&&!balanceFresh()?'Last known · ':'';
  return prefix+(noPause()?'Net balance · NO PAUSE':'Fixed · '+floor+' drawdown pause');
}
function breakerPolicy(){
  if(!riskLimits())return unverifiedRisk;
  if(awaitingProfile())return 'At first funding, net balance has no account-wide pause. Repeated losses can consume the wallet. Fixed limits pause swaps below '+floor+' for at least 24 hours.';
  if(noPause())return lossWarning+' The 15% hard stop per trade, 10 votes and both veto approvals still apply.';
  return 'Below '+floor+(stopsPolicy()?', entries and take profits pause for at least 24 hours. Only hard and trailing stops may run with a verified, authorized session.':', all buys and sells pause for at least 24 hours. The pause includes protective stops.');
}
function drawProfile(){
  $('entrySize').textContent=ticket(true);
  $('profileLabel').textContent=statusData.portfolio?profileName():'Checking risk profile';
  $('profileLabel').classList.toggle('caution',noPause()||invalidRisk());
}
const coverage=flag=>flag===true?'Available':flag===false?'Incomplete':'Not reported';
const inputs=[
  {key:'x',label:'X',roles:['X_SENTIMENT'],tip:'Weir samples public X posts on a free allowance. An authorized local export also works. Both five-minute windows need original posts about the exact token address. A partial search cannot earn a YES.'},
  {key:'tg',label:'Telegram',roles:['TG_SCANNER'],tip:'Pip checks voluntary posts or an authorized local export for the exact token address. Both five-minute periods need 5 or more posts from at least 3 authors after removing forwards and copies. One original must be no more than 120 seconds old. A YES needs at least 10 independent authors in the latest period, at least 25% author growth and at most 25% suspect posts. Pip checks for matching X copies when an X sample is available.'},
  {key:'dev',label:'Creator',roles:['DEV_WATCHER'],tip:'When the wallet is idle, the public reader can check older pages. Dev Check needs every successful transaction and independent checks of earlier launches. An incomplete history stays unverified.'},
  {key:'migration',label:'Migration',roles:['MIGRATION'],tip:'The migration check needs a completed curve and a matching active PumpSwap pool. Unrelated pools are outside this check.'},
  {key:'volume',label:'Volume',roles:['VOLUME_ANALYST'],tip:'Volume Flow checks five-minute activity, the share of buys by count and dollar value, and repeated trading. Smart Money checks whether several large or tracked wallets accumulated tokens. A few big buys can outweigh many small sales.'},
  {key:'quote',label:'Entry/exit',roles:['LIQUIDITY_WARDEN','SNIPER_EXEC','EXIT_MANAGER'],tip:'Pip prices the buy, then checks selling the minimum tokens it would receive through the same pool. Each side must stay within 1% impact. Both quotes expire after 60 seconds. The wallet rechecks the final size, fees and account costs.'}
];
const strengthInputs=[
  {key:'strength',label:'Price strength',roles:['X_SENTIMENT'],rolling:true,tip:'Three prices from the same pool must rise twice, five to ten minutes apart, for a total gain of 1% to 12%.'},
  {key:'depth',label:'Pool stability',roles:['TG_SCANNER'],rolling:true,tip:'Over at least ten minutes, each price-adjusted liquidity reading must stay at or above 95% of the first. Pip needs three distinct readings from the same pool.'},
  {key:'holders',label:'Holder stability',roles:['DEV_WATCHER'],rolling:true,tip:'Three verified holder checks must span at least ten minutes. The top ten share can rise by at most 0.50 percentage points and the largest share by 0.25. Contract and authority checks must pass. A recorded issuer warning blocks entry.'},
  ...inputs.slice(3)
];
const inputsFor=s=>usesStrength(s)?strengthInputs:inputs;
const inputFor=(role,s)=>inputsFor(s).find(src=>src.roles.includes(role));
const inputRows=()=>scans().filter(s=>!legacy(s));
const textValue=v=>typeof v==='string'?v.trim():'';
const sourceLine=src=>src.rolling?'Same-pool reviews from the last hour':textValue(statusData.sources?.[src.label]);
const stateTone=state=>state==='Risk flag'?'red':state==='Complete'?'green':['Inactive','Not reported','No reviews'].includes(state)?'gray':'amber';
function evidenceState(value,detail){
  if(/^(?:creator risk flag|adverse creator)/i.test(detail))return 'Risk flag';
  if(/^[1-3]\/[1-3] prior RugCheck reports, prior liquidity flagged high risk$/i.test(detail))return 'Risk flag';
  if(/\bImpact \d+(?:\.\d+)?% exceeds the \d+(?:\.\d+)?% cap\b/i.test(detail))return 'Risk flag';
  if(value===true)return 'Complete';
  if(/review limit reached|beyond 32 signatures/i.test(detail))return 'History limit';
  if(/signature check pending|history paging in progress|transactions verified \d+\/\d+.*(?:pending|extended public review)/i.test(detail))return 'In progress';
  if(/^channel sizes only/i.test(detail))return 'Sizes only';
  if(/collecting prior 5m windows|warming up/i.test(detail))return 'Warming up';
  if(/free sample cooling|daily limit|daily allowance|free credits low|insufficient room for a \d+-post sample|(?:insufficient|not enough) (?:free |Weir )?credits?/i.test(detail))return 'On hold';
  if(/quote skipped|search skipped|^search saved\b/i.test(detail))return 'Skipped';
  if(/unconfigured|not configured|no (?:api )?key|setup required|disabled until|(?:token|settings|key|export) missing|check (?:bearer|x read)|missing (?:key|export|token)|choose bot|consent unconfirmed|dedicated bot needed/i.test(detail))return 'Unconfigured';
  if(/^(?:off|(?:bot )?disabled|inactive|not enabled|not requested|not eligible|outside |unsupported|skipped|wallet preflight only)\b/i.test(detail))return 'Inactive';
  if(/unavailable|timed out|rate limit|cooldown|budget exhausted|access denied|request failed|bot queue overloaded/i.test(detail))return 'Unavailable';
  if(value===false||/incomplete|stale|no (?:fresh|original|verified)|needs |insufficient/i.test(detail))return 'Missing evidence';
  return 'Not reported';
}
// Display only. A quote check counts one candidate, never HTTP calls, votes or orders.
function quoteObservation(row){
  const status=typeof row?.quote_status==='string'?row.quote_status.trim():'';
  const check=typeof row?.quote_check==='string'?row.quote_check.trim():'';
  const stated=status||check,covered=row?.quote_coverage;
  const checked=/^(?:Jupiter )?two-way quote checked$/i;
  const done=checked.test(stated);
  if(covered===true){
    const recorded=/^Jupiter · \d+\.\d{2} → \d+\.\d{6} USDC min, before network costs · Highest impact (?:0\.\d{3}|1\.000|above 1)%$/;
    if(!done||['quote_status','quote_check'].some(k=>Object.hasOwn(row,k)&&typeof row[k]!=='string')||
       check&&!checked.test(check)&&!recorded.test(check))return 'conflict';
    return check.endsWith('above 1%')?'pairRisk':'pair';
  }
  if(done||covered!==false)return 'conflict';
  if(stated==='Quote skipped after a failed safety check')return 'safety';
  if(/^Quote skipped\b/.test(stated))return 'skip';
  if(/^Quote deferred\b/.test(stated))return 'defer';
  if(/\bImpact \d+(?:\.\d+)?% exceeds the 1% cap\b/i.test(stated))return 'impact';
  if(/quote expired|expired (?:quote|round trip|market evidence)/i.test(stated))return 'aged';
  if(/^(?:entry|exit) (?:no public Jupiter quote \(HTTP 400\)|unsupported|route misses|no supported Jupiter route)/i.test(stated))
    return /^entry/i.test(stated)?'buy':'sell';
  if(/timed out|rate limited|cooldown|connection (?:failed|timeout)/i.test(stated))return 'unavailable';
  return 'unknown';
}
function quoteReviewInfo(status,rows,current,now=Date.now()/1000){
  const kinds=rows.map(quoteObservation),total=kinds.length,m=status?.quote_monitor;
  const n=kind=>kinds.filter(value=>value===kind).length;
  const count=n('pair')+n('pairRisk'),skips=n('skip')+n('safety')+n('defer');
  const src=status?.sources,marks=typeof src?.Jupiter==='string'?src.Jupiter:'';
  const reports=typeof src?.RugCheck==='string'?/^([0-6])\/([1-6]) reports?$/.exec(src.RugCheck):null;
  const failure=typeof src?.['RugCheck detail']==='string'?/^(?:1 connection timeout|[2-6] connection timeouts)$/.exec(src['RugCheck detail']):null;
  const detail=reports&&failure&&+failure[0][0]<=+reports[2]-reports[1]?failure[0]:'';
  const integer=v=>Number.isSafeInteger(v)&&v>=0&&v<=total;
  const consistent=m&&typeof m==='object'&&!Array.isArray(m)&&Object.keys(m).length===7&&total<=6&&
    Number.isSafeInteger(m.cycle)&&m.cycle>0&&m.cycle===status.cycle&&
    Number.isFinite(m.at)&&m.at>0&&m.at===status.at&&m.at<=now&&
    [m.skipped,m.requested,m.complete,m.failed].every(integer)&&
    m.skipped+m.requested===total&&m.complete+m.failed===m.requested&&
    m.complete===count&&m.skipped===skips&&!n('conflict')&&
    Number.isFinite(m.fresh_until)&&(count?m.fresh_until>0&&m.fresh_until<=m.at+60:m.fresh_until===0)&&
    !(count&&/^No quote requested$/i.test(marks));
  const bad=!!n('conflict')||m!==undefined&&!consistent;
  const lines=[];
  if(!current)lines.push('Earlier scan.');
  if(status?.risk_outage===true)lines.push('Risk data missing. Entries blocked.');
  if(reports&&+reports[1]<+reports[2])lines.push('Wait for fresh RugCheck reports.');
  if(bad)lines.push('Quote counts do not match this scan.');
  else if(consistent&&!total)lines.push('No candidates. No quotes requested.');
  else if(consistent)lines.push(m.requested+' of '+total+(total===1?' candidate':' candidates')+' sent for quote checks.');
  else if(!total||skips!==total)lines.push('Quote check count unavailable.');
  else lines.push('No quotes requested.');
  if(skips)lines.push(skips+' skipped'+(n('safety')===skips?' after a safety check failed.':'.'));
  if(n('safety')&&skips!==n('safety'))lines.push('Safety check failed for '+n('safety')+'.');
  if(consistent&&m.failed)lines.push(m.failed+' failed.');
  if(n('defer'))lines.push('Pricing deferred.');
  if(n('buy'))lines.push('Buy route refused.');
  if(n('sell'))lines.push('Sell route refused.');
  if(n('impact')||n('pairRisk'))lines.push('Price impact over 1%.');
  if(n('aged'))lines.push('Quote expired or missing.');
  if(n('unavailable'))lines.push('Quote service unavailable or delayed.');
  if(count)lines.push(count+' two-way '+(count===1?'quote':'quotes')+' at review.');
  if(count&&consistent&&m.fresh_until<now)lines.push('All recorded pairs expired.');
  else if(count&&consistent&&current===true&&status.risk_outage===false&&!n('pairRisk')&&
          rows.every(row=>!row.quote_coverage||row.quote_check?.trim()))
    lines.push(m.fresh_until===now?'Latest pair expires now.':'Latest pair expiry still ahead.');
  else if(count)lines.push('Current validity unknown.');
  if(/\bUSD marks\b/.test(marks))lines.push('USD marks are reference prices only.');
  const label=bad?'Unverified':!total?'No reviews':!current?'Earlier scan':
    count&&consistent&&m.fresh_until<now?'Expired':n('pairRisk')?'Risk flag':count===total?'At review':
    count?'Partial':skips===total?'Skipped':n('impact')?'Risk flag':n('buy')||n('sell')?'Refused':'Unverified';
  return {label,count,note:lines.join(' '),detail};
}
function evidenceFor(src,row,current=false){
  if(src.rolling){
    const v=row.votes?.find(v=>v.agent===src.roles[0]),detail=textValue(v?.reason);
    const measured=validStrengthPath(row)&&
      Number.isInteger(v?.confidence)&&v.confidence>0&&v.confidence<=100&&detail;
    const alert=src.key==='holders'&&v?.vote==='NO'&&/issuer warning|contract or authority check failed/i.test(detail);
    return {state:!measured?'Missing evidence':alert?'Risk flag':'Complete',detail};
  }
  const detail=textValue(row[src.key+'_status'])||(src.key==='quote'?textValue(row.quote_check):'');
  let state=evidenceState(row[src.key+'_coverage'],detail||(current?sourceLine(src):''));
  if(src.key==='quote'){
    const kind=quoteObservation(row);
    if(kind==='conflict')state='Unverified';
    if(kind==='defer')state='Deferred';
    if(kind==='buy'||kind==='sell')state='Refused';
    if(kind==='aged')state='Expired or missing';
    if(kind==='pairRisk')state='Risk flag';
  }
  if(src.key==='tg'&&row.tg_coverage!==true){
    if(/^No (?:public Telegram link|verified public discussion)\b/i.test(detail))state='No group';
    else if(/^(?:Bot not a group member|Member mode · waiting for group access)$/i.test(detail))state='Needs invite';
    else if(/^Group membership unverified$/i.test(detail))state='Unavailable';
    else if(/^No (?:direct )?opt-ins for this mint$/i.test(detail))state='No opt-ins';
    else if(/^needs two active 5m windows$/i.test(detail))state='Collecting';
    else if(/^(?:Guest|Member) Mode · (?!warming up|receiving opt-ins)/i.test(detail))state='Unavailable';
  }
  return {state,detail};
}
function sourceReview(src,rows=inputRows()){
  const states=rows.map(row=>evidenceFor(src,row,true).state);
  const count=src.key==='quote'?rows.filter(row=>['pair','pairRisk'].includes(quoteObservation(row))).length:
    src.rolling?states.filter(s=>s==='Complete').length:rows.filter(row=>row[src.key+'_coverage']===true).length,total=rows.length;
  const flags=[...new Set(states)];
  const fallback=evidenceState(undefined,sourceLine(src));
  const state=!total?(fallback==='Not reported'?'No reviews':fallback):flags.includes('Risk flag')?'Risk flag':
    flags.length===1?flags[0]:count?'Partial':flags.includes('In progress')?'In progress':
    flags.every(s=>['On hold','Skipped'].includes(s))?'On hold':
    flags.includes('Warming up')?'Warming up':flags.includes('History limit')?'History limit':
    flags.includes('Unavailable')?'Unavailable':flags.includes('Collecting')?'Collecting':
    flags.every(s=>['No group','No opt-ins','Needs invite'].includes(s))?
      (flags.includes('No opt-ins')?'No opt-ins':'Needs invite'):'Missing evidence';
  // Older summaries stored only a coverage bit. Keep that historical count separate from verified pairs.
  const reported=src.key==='quote'?count+rows.filter(row=>row.quote_coverage===true&&
    !Object.hasOwn(row,'quote_status')&&!Object.hasOwn(row,'quote_check')).length:count;
  return {src,state,count:reported,verifiedCount:count,total,states};
}
function evidenceHint(item,rows){
  const {src,state,states}=item;
  const roles=src.roles.map(n=>roleLabel(n)).join(' · ');
  if(src.rolling)return {strength:'Two rises · 1% to 12% total',depth:'Adjusted depth stays at 95% or more',holders:'Required · issuer warnings block entry'}[src.key];
  if(!rows.length)return roles;
  if(src.key==='x'&&state==='On hold')return 'X Sentiment · Free search paused';
  if(src.key==='x'&&state==='Skipped'){
    const reports=rows.map(r=>textValue(r.x_status)||sourceLine(src));
    if(reports.every(r=>/no qualifying gap to 10/i.test(r)))return 'X Sentiment · No qualifying gap to 10';
    if(reports.every(r=>/another candidate got/i.test(r)))return 'X Sentiment · Another token selected';
    if(reports.every(r=>/waiting for a verified wallet size/i.test(r)))return 'X Sentiment · Waiting for wallet size';
    if(reports.some(r=>/^search saved\b/i.test(r)))return 'X Sentiment · Search saved';
    return 'X Sentiment · No eligible quote';
  }
  if(src.key==='tg'&&state==='Sizes only'){
    const n=rows.filter(row=>Number.isSafeInteger(row.tg_members)).length;
    return 'TG Scanner · '+(n?n+' public '+(n===1?'count':'counts'):'No counts found')+', no posts';
  }
  if(src.key==='tg'){
    const direct=rows.some(row=>row.tg_source==='Direct opt-ins');
    if(direct&&state==='No opt-ins')return 'TG Scanner · Awaiting direct opt-ins';
    if(direct&&state==='Warming up')return 'TG Scanner · Building 10 min history';
    if(state==='No group')return 'TG Scanner · No verified discussion';
    if(state==='Needs invite')return textValue(statusData.sources?.['Telegram growth'])?
      'TG Scanner · Invite for posts only':'TG Scanner · Moderator must add bot';
    if(state==='No opt-ins')return 'TG Scanner · Awaiting contributions';
    if(state==='Collecting')return 'TG Scanner · Needs two active periods';
    if(state==='Warming up'){
      const progress=/warming up \(([0-9])\/10 min\)/.exec(textValue(statusData.sources?.['Telegram stream']));
      return 'TG Scanner · '+(progress?progress[1]+'/10 min observed':'Building 10 min history');
    }
  }
  if(src.key==='dev'&&states.includes('Risk flag'))return 'Dev Check · Warning found';
  if(src.key==='dev'&&states.includes('In progress'))return 'Dev Check · '+states.filter(s=>s==='In progress').length+' pending';
  if(src.key==='dev'&&state==='History limit')return 'Dev Check · Older activity unknown';
  if(src.key==='volume'&&state==='Warming up'){
    const counts=rows.map(r=>/Collecting prior 5m windows \(([0-2])\/3\)/i.exec(r.volume_status||''))
      .filter(Boolean).map(m=>Number(m[1]));
    return 'Volume Flow · '+(counts.length&&Math.max(...counts)>0?'Up to '+Math.max(...counts)+'/3 prior 5m periods':'Collecting 5m periods');
  }
  if(src.key==='migration'&&state==='Complete')return 'Pool and token match';
  if(src.key==='quote'&&state==='Risk flag')return 'Jupiter · Price impact over limit';
  if(src.key==='quote'&&state==='Partial')return 'Jupiter · Buy and sell quotes';
  return roles;
}
function telegramConnections(feeds){
  // Group and contribution counts describe the whole reader, never one ballot.
  return [['Channel sizes','Telegram'],['Telegram stream','Telegram stream'],
    ['Telegram groups','Recent groups'],['Telegram opt-ins','Group opt-ins'],
    ['Telegram direct','Direct opt-ins'],['Telegram growth','Telegram growth · no vote']]
    .map(([key,label])=>[label,textValue(feeds?.[key])]).filter(([,text])=>text);
}
function telegramSource(row){
  return ['Direct opt-ins','Verified group'].includes(row.tg_source)?row.tg_source:'';
}
function participationDetails(row){
  const sample=row.tg_window;
  if(telegramSource(row)!=='Direct opt-ins'||!sample||
     typeof sample!=='object'||Array.isArray(sample)||Object.keys(sample).length!==3||
     ![sample.seconds,sample.previous,sample.current].every(v=>Number.isSafeInteger(v)&&v>=0)||
     sample.seconds>600||sample.previous+sample.current>1000||
     (sample.seconds<=300&&sample.previous>0)||(!sample.seconds&&sample.current>0))return [];
  const remaining=Math.ceil((600-sample.seconds)/60);
  const details=[['Tracking this token',remaining?remaining+' min left in first window':'Full 10 min observed'],
    ['Previous 5 min',sample.previous+' accounts before copy checks'],
    ['Latest 5 min',sample.current+' accounts before copy checks']];
  // Raw participation is only an upper bound on the latest independent
  // authors. The voter keeps all earlier authors as the growth baseline.
  if(!remaining){
    const minimum=Math.max(10,Math.ceil(sample.previous*5/4));
    const gaps=[];
    if(sample.previous<3)gaps.push('Earlier period needs at least 3 accounts');
    if(sample.current<minimum)gaps.push('Latest period needs at least '+minimum+' independent authors'+
      (minimum>10?' for 25% growth':''));
    if(gaps.length)details.push(['Account shortfall',gaps.join('. ')]);
    else if(row.tg_coverage!==true){
      const why=textValue(row.tg_status);
      const hint=['no fresh mentions','no fresh original opt-ins'].includes(why)?
        'No qualifying original in the last 120 seconds':
        why==='needs two active 5m windows'?'Both periods need 5 original posts from at least 3 authors':
        'Counts alone cannot verify original posts, freshness or growth';
      details.push(['Evidence needed',hint]);
    }
  }
  return details;
}
function growthDetails(row){
  const detail=textValue(row.tg_growth);
  if(!detail)return [];
  const parts=detail.split(' · ');
  const fields=[['Growth study · no vote',parts.slice(0,2).join(' · ')]];
  if(parts.length===3)fields.push(['Pool activity',parts[2]]);
  return fields;
}
function telegramGuide(){
  const feeds=statusData.sources||{};
  const direct=!!textValue(feeds['Telegram direct']);
  const guest=textValue(feeds['Telegram stream']).startsWith('Guest Mode · ')||
    textValue(feeds['Channel sizes']).endsWith('and guest opt-ins');
  const waiting=!direct&&textValue(feeds['Telegram stream'])==='Member mode · waiting for group access';
  const intro=direct?'<strong>Direct opt-ins</strong> let people send original comments to the bot without a group invite. The counts show tracked tokens and accepted submissions before author checks. Direct comments cannot establish public group activity. Enrolled groups take priority. Pip never combines the two sources.':
    guest?'<strong>Guest Mode</strong> accepts voluntary mentions in verified public discussions.':
    '<strong>Member mode</strong> needs a group moderator to add the bot as an ordinary member. Keep privacy mode on and grant no admin rights. Pip never joins or posts on its own.';
  const controls=direct?' Choose <strong>U</strong> to stop direct opt-ins or <strong>8</strong> to stop both sources.':
    guest?'':' Use <strong>M</strong> to enable member mode, <strong>D</strong> to add direct opt-ins or <strong>8</strong> to turn off both.';
  const pending=waiting?'<p><strong>No enrolled groups yet.</strong> Pip checks group access and leaves the bot’s messages unread.</p>':'';
  const study=textValue(feeds['Telegram growth'])||inputRows().some(row=>textValue(row.tg_growth))?
    '<p><strong>Public growth study</strong> · No invite needed. Pip compares public member counts over ten minutes across tracked tokens. It flags spikes and reversals. Bots can inflate counts. Pool activity is a separate measure of trading. This study cannot give TG Scanner a YES or trigger a purchase.</p>':'';
  const guide=direct?' The guide shows eligible token addresses, the private command format and how to withdraw consent. Each contributor must opt in personally. Pip sends no messages.':'';
  return pending+'<p>'+intro+' Only voluntary submissions count. Group size alone cannot earn a YES.</p>'+
    '<p>Open <strong>Connect Social.cmd</strong> and choose <strong>9</strong> for the private participation guide.'+guide+controls+' Keep credentials out of chat.</p>'+study;
}
function telegramBallot(row){
  if(row.faults?.length||!currentRoleBallot(row))return '';
  const ballot=row.votes.find(v=>v.agent==='TG_SCANNER');
  if(!ballot||(ballot.vote==='YES'&&row.tg_coverage!==true))return '';
  // Show the reported decision. Rounded percentages cannot decide a close vote.
  const result=' · TG Scanner voted '+ballot.vote;
  if(row.tg_coverage!==true)return result;
  const metrics=/^([0-9]{1,4}) independent authors, ([+-][0-9]{1,6})% activity, ([0-9]{1,3})% suspect, /.exec(textValue(ballot.reason));
  const coverageNote=textValue(ballot.reason).endsWith(', no X comparison')?' · No X comparison':'';
  return metrics?result+' · '+metrics[1]+' independent authors, '+metrics[2]+'% growth, '+metrics[3]+'% suspect'+coverageNote:result;
}
function connectionRows(feeds){
  const result=[];
  const x=textValue(feeds['X connection']);
  const limit=textValue(feeds['X allowance']);
  if(x){
    const [auth,credits]=x.split(' · ');
    result.push(['X access',auth]);
    if(credits&&auth==='Weir verified')result.push(['Weir balance',credits]);
    if(x.includes('narrower read:x'))result.push(['Key permissions','Broader than needed · see X']);
  }
  if(limit.startsWith('Weir quota unavailable'))result.push(['X allowance',limit]);
  else if(limit){
    const [usage,cap,delay]=limit.split(' · ');
    result.push(['X allowance',usage]);
    if(cap)result.push(['Daily limit',cap]);
    if(delay)result.push(['Next search',delay.replace('searches paused until at least ','No earlier than ')]);
  }
  const selection=textValue(feeds['X selection']);
  if(selection)result.push(['X selection',selection]);
  return result.concat(telegramConnections(feeds));
}
function sniperDetails(row){
  const chart=textValue(row.sniper_trigger);
  if(!chart)return [];
  const fields=[['Entry chart',chart]];
  if(!row.faults?.length&&currentRoleBallot(row)){
    const vote=row.votes.find(v=>v.agent==='SNIPER_EXEC');
    if(vote.vote==='NO'||(chart==='Entry trigger met'&&row.quote_coverage===true))
      fields.push(['Sniper vote',vote.vote]);
  }
  return fields;
}
function flowVotes(row){
  // Compare the two workers on this token. Rounded figures and discovery counts never set the result.
  if(row.source!=='live'||row.faults?.length||!currentRoleBallot(row))return '';
  const votes=['WHALE_TRACKER','VOLUME_ANALYST'].map(name=>row.votes.find(v=>v.agent===name));
  if(votes[1].vote==='YES'&&row.volume_coverage!==true)return '';
  return '<section class="flowVotes" aria-label="Recorded votes for '+esc(row.symbol||'this token')+'">'+
    votes.map(v=>'<article><div class="bar"><b>'+esc(roleLabel(v.agent,row))+'</b><span class="pill '+
      (v.vote==='YES'?'green':'gray')+'">'+v.vote+'</span></div><p>'+
      esc(textValue(v.reason)||'No reason recorded')+'</p></article>').join('')+'</section>';
}
function selectionGuide(key,rows){
  if(key==='volume'&&textValue(statusData.sources?.['Flow search']))
    return '<p><strong>Flow search</strong> looks for markets with a five-minute price change of 0–25% and buys making up 52–85% of trades. A surge needs at least 1.5 times the median five-minute volume. For a funded wallet, Pip favors affordable routes and gives extra priority to surges with at least $3,000 of turnover. Smaller surges still qualify for review. Only fresh wallet activity can earn a YES.</p>';
  if(key==='x'&&textValue(statusData.sources?.['X selection']))
    return '<p><strong>Free X searches</strong> · For a funded wallet, Pip looks for a usable quote with both veto checks clear. At nine YES votes, X could supply the tenth. At eight, both X and Telegram must agree. Pip can start one early check on a promising eight if all 50 daily free credits remain. It keeps at least 20 for later and may reuse the same posts for 75 seconds. A new price and a fresh vote are still required. Eligibility is estimated first. The other counts come from the final review. The free allowance still applies.</p>';
  if(key==='quote'&&rows.some(row=>textValue(row.sniper_trigger)))
    return '<p><strong>Route limits</strong> · For verified PumpSwap pools, an idle, connected trading wallet lets the scanner check SOL routes and, with the market strategy, direct USDC routes. The wallet independently prices the final size including network costs and any required account deposits. Pip keeps your wallet address out of the preview. A complete quote can still fail the 95% minimum return after estimated network fees.</p>'+
      '<p><strong>Entry chart</strong> · Sniper needs at least three recent closes, positive momentum up to 25% and a five-minute change of 0–25%. Price must reach the recent average and stay within 28% of the low. Even with a ready chart, the quote, wallet size or costs can still cause a NO.</p>';
  return '';
}
function sourceSummary(){
  const rows=inputRows(),items=inputsFor().map(src=>{
    const review=sourceReview(src,rows);
    return {...review,count:review.verifiedCount};
  });
  const gaps=items.filter(x=>x.state!=='Complete');
  const count=items.length-gaps.length;
  const names=gaps.slice(0,2).map(x=>x.src.label).join(', ')+(gaps.length>2?' +'+(gaps.length-2):'');
  const checks=items.reduce((n,x)=>n+x.count,0),total=rows.length*items.length;
  return {items,count,gaps,label:total?checks+' of '+total+' checks':'No reviews',hint:rows.length?(names||'All six inputs reported'):'Waiting for candidates'};
}
function openSource(key){
  const src=inputsFor().find(x=>x.key===key);
  if(!src)return;
  const rows=inputRows(),{state,verifiedCount:count,total}=sourceReview(src,rows);
  const quotes=key==='quote'?quoteReviewInfo(statusData,rows,connected()&&currentScan()):null;
  const connection=key==='x'?['X connection','X allowance','X selection','X timing']:
    key==='volume'?['Flow search','Trade samples','GeckoTerminal','Shrine']:key==='quote'?['Sniper entry']:[];
  const details=key==='tg'?telegramConnections(statusData.sources):
    connection.filter(label=>textValue(statusData.sources?.[label])).map(label=>[label,statusData.sources[label]]);
  const detail=rows.map(row=>{
    const item=evidenceFor(src,row,true);
    const extra=key==='tg'&&Number.isSafeInteger(row.tg_members)?row.tg_members.toLocaleString('en-US')+' public members':
      key==='tg'?textValue(row.tg_public_status):key==='quote'?textValue(row.quote_check):'';
    const vote=key==='tg'?telegramBallot(row):src.rolling&&validStrengthPath(row)?
      ' · Vote '+row.votes.find(v=>v.agent===src.roles[0]).vote:'';
    const context=key==='tg'?growthDetails(row):key==='quote'?sniperDetails(row):[];
    if(key==='tg')context.unshift(...participationDetails(row));
    if(key==='tg'&&telegramSource(row))context.unshift(['Telegram source',telegramSource(row)]);
    return scanRow(row)+'<p><strong>'+esc((quotes&&item.state==='Complete'?'At review':item.state)+vote)+'</strong> · '+esc(item.detail||'No additional source detail')+
      (extra&&extra!==item.detail?' · '+esc(extra):'')+'</p>'+(context.length?grid(context):'')+
      (key==='volume'?flowVotes(row):'');
  }).join('');
  modal(src.label+' evidence',grid([['Coverage',quotes?quotes.label:state],['Complete reviews',count+' of '+total],
    ['Used by',src.roles.map(name=>roleLabel(name)).join(' · ')],...details,['Source report',sourceLine(src)||'Not reported']])+
    (quotes?'<p>'+esc(quotes.note.replace(/Latest pair (?:expiry still ahead|expires now)[.]/,'Reopen to recheck expiry.'))+'</p>':'')+'<p>'+esc(src.tip)+'</p>'+selectionGuide(key,rows)+(key==='x'&&textValue(statusData.sources?.['X connection']).includes('narrower read:x')?
      '<p><strong>Your key has extra permissions.</strong> In Weir, create a replacement with only <strong>read:x</strong>. Save it privately in <strong>Connect Social.cmd</strong> under option 3. Verify it using <strong>Check Social.cmd</strong> before revoking the old key. Keep all keys out of chat.</p>':
      key==='tg'?telegramGuide():
      key==='x'?'<p>Optional free setup is available locally in <strong>Connect Social.cmd</strong>. Never paste credentials into chat.</p>':'')+
    '<h3>Last scan</h3>'+(detail||'<p>No candidate reviews available.</p>')+
    '<button class="sheetAction" data-open="sources">Data connections '+icon('right')+'</button>');
}
function discoveryLinks(s){
  if(usesStrength(s))return '';
  // Public lookups only. Never treat a listed profile as a measured social signal.
  const allowX=/^https:\/\/x\.com\/(?:i\/communities\/[0-9]{1,20}|[A-Za-z0-9_]{1,15}(?:\/status\/[0-9]{1,20})?)$/;
  const allowTG=/^https:\/\/t\.me\/[A-Za-z][A-Za-z0-9_]{3,31}$/;
  const links=[['X',s.x_link,allowX],['Telegram',s.tg_link,allowTG]].filter(([,url,pattern])=>
    typeof url==='string'&&pattern.test(url)&&!/\s/.test(url)&&
    !/^https:\/\/(?:x\.com|t\.me)\/(?:intent|share|login|logout|compose|messages|settings|search|explore|home|joinchat|addstickers|proxy|socks|iv|confirmphone)(?:\/|$)/i.test(url));
  if(!links.length)return '';
  return '<div class="discovery">'+links.map(([name,url])=>'<a href="'+esc(url)+'" rel="noopener noreferrer" target="_blank" referrerpolicy="no-referrer">'+name+' '+icon('external',13)+'</a>').join('')+
    '<small>Discovery only. A link adds no evidence or votes.</small></div>';
}
function publicContext(s){
  if(usesStrength(s))return textValue(s.market_context)?'<h3>Public context</h3>'+grid([['Binance Web3',s.market_context]]):'';
  const fields=[];
  if(Number.isSafeInteger(s.tg_members)&&s.tg_members>=0)fields.push(['Telegram members',s.tg_members.toLocaleString('en-US')]);
  if(textValue(s.tg_public_status))fields.push(['Public channel',s.tg_public_status]);
  fields.push(...growthDetails(s));
  if(textValue(s.market_context))fields.push(['Binance Web3',s.market_context]);
  return fields.length?'<h3>Public context</h3>'+grid(fields)+
    '<p>Channel size does not measure message activity. Public context adds no votes.</p>':'';
}
const marketCount=s=>num(s.market_screen?.yes)?s.market_screen.yes+'/9':'—';
const marketReason=s=>s.market_screen?.reason||'Incomplete ballot';
function tradingResult(p=book()){
  if(!p.wallet||p.funded===false||!num(p.equity))return null;
  if(Object.hasOwn(p,'trading_pnl'))return num(p.trading_pnl)?p.trading_pnl:null;
  if(Object.hasOwn(p,'external_debits_usd')){
    if(!num(p.external_debits_usd)||p.external_debits_usd<0||!num(p.capital)||p.capital<=0)return null;
    return +(p.equity-p.capital+p.external_debits_usd).toFixed(9);
  }
  return num(p.realized)&&num(p.unrealized)?p.realized+p.unrealized:null;
}
const signedPnl=n=>!num(n)?'—':!n?usd(0):Math.abs(n)>=.005?signed(n):
  (n<0?'−':'+')+(Math.abs(n)<.0001?'under $0.0001':'$'+Math.abs(n).toFixed(4));
// Even a wallet with no fills is marked in USD as SOL and USDC prices change.
function holdingsOnly(p=book()){
  return Boolean(p.wallet&&p.funded===true&&p.pending===false&&p.realized===0&&p.external_debits_usd===0&&
    Array.isArray(p.history)&&p.history.length===0&&Array.isArray(p.positions)&&p.positions.length===0);
}
const pnlTitle=(p=book())=>holdingsOnly(p)?'Wallet change':'Trading P&L';
const solBalance=p=>Number.isSafeInteger(p.lamports)&&p.lamports>=0?
  (p.lamports/1e9).toLocaleString('en-US',{minimumFractionDigits:3,maximumFractionDigits:9})+' SOL':'—';
function assetBreakdown(p){
  if(!p.wallet||!num(p.equity)||!num(p.cash)||p.cash<0||solBalance(p)==='—')return '';
  const open=Array.isArray(p.positions)?p.positions.length:0;
  return usdc(p.cash)+' USDC  +  '+solBalance(p)+(open?'  +  '+open+(open===1?' position':' positions'):'');
}
const markNote='No swaps recorded. SOL and USDC prices can change the wallet’s dollar value.';
const hasDebit=()=>num(book().external_debits_usd)&&book().external_debits_usd>0;
function debits(){
  if(!hasDebit())return '';
  const p=book(),d=p.last_external_debit;
  const rows=[['External debits',usd(p.external_debits_usd)]];
  if(num(d?.usd))rows.push(['Last debit',usd(d.usd)+' · '+day(d.at)+' '+when(d.at,true)]);
  if(num(d?.usdc_raw)&&d.usdc_raw>0)rows.push(['USDC in last debit',usdc(d.usdc_raw/1e6)]);
  if(num(d?.lamports)&&d.lamports>0)rows.push(['SOL in last debit',(d.lamports/1e9).toFixed(9)]);
  return '<h3>Outside wallet activity</h3>'+grid(rows)+'<p>Cash or SOL moved outside Pip. These amounts reduce the equity used for risk checks and are excluded from trading P&amp;L. Verify unexpected debits in your wallet.</p>';
}
const shape=s=>s.entered?['Bought','green']:s.vetoes?.length?['Vetoed','red']:s.faults?.length?['Fault','amber']:s.approved?['Vote passed','green']:['Skipped','gray'];
const pill=s=>{const [word,css]=shape(s);return '<span class="pill '+css+'">'+word+'</span>'};
const key=s=>(s.archived?'saved-'+Number(s.at)+'-':'')+(usesStrength(s)?'strength-':'')+Number(s.cycle)+'-'+String(s.mint).replace(/[^a-zA-Z0-9-]/g,'');
const selected=new Map();
function remember(s){selected.set(key(s),s);if(selected.size>280)selected.delete(selected.keys().next().value);return key(s)}
function token(s){
  const colors=[['#172f49','#87c2ff'],['#2b2847','#b7a3ff'],['#392c1e','#f5bb70'],['#153933','#73e2b6'],['#3a2234','#ff9cce'],['#173439','#64d9e7']];
  const n=[...String(s.mint)].reduce((a,x)=>a+x.charCodeAt(0),0)%colors.length;
  return '<span class="token"><span class="mark" style="--tint:'+colors[n][0]+';--mark:'+colors[n][1]+'">'+esc(String(s.symbol||'?').replace(/^\$/,'').slice(0,1).toUpperCase())+'</span><b>'+tokenName(s)+'</b></span>';
}
function grid(rows){return '<dl class="metaGrid">'+rows.map(([label,value])=>'<div><dt>'+esc(label)+'</dt><dd>'+esc(value)+'</dd></div>').join('')+'</dl>'}
function modal(title,body){
  $('modalTitle').textContent=title;
  $('modalBody').innerHTML='<small>Snapshot opened '+esc(when(Date.now()/1000,true))+' · Reopen to refresh</small>'+body;
  if(!$('sheet').open)$('sheet').showModal();
  $('sheet').scrollTop=0;
}
function currentRoleBallot(s){
  return Array.isArray(s.votes)&&s.votes.length===12&&
    s.votes.every(v=>v&&typeof v.agent==='string'&&Object.hasOwn(labels,v.agent)&&['YES','NO'].includes(v.vote))&&
    new Set(s.votes.map(v=>v.agent)).size===12&&!legacy(s)&&
    s.yes===s.votes.filter(v=>v.vote==='YES').length&&Array.isArray(s.vetoes)&&
    s.vetoes.every(v=>vetoRoles.includes(v))&&new Set(s.vetoes).size===s.vetoes.length&&
    s.votes.every(v=>!vetoRoles.includes(v.agent)||(v.vote==='NO')===s.vetoes.includes(v.agent));
}
// Use the account and evidence from this ballot, never the session open now.
function validStrengthPath(s){
  if(!usesStrength(s)||!currentRoleBallot(s)||s.source!=='live'||s.entered!==false||
     !Array.isArray(s.faults)||s.faults.length||!num(s.market_at)||s.market_at<=0||!num(s.at)||s.market_at>s.at)return false;
  const path=s.vote_path,failed=failedRequired(s);
  return Array.isArray(path?.required_no)&&path.required_no.length===failed.length&&
    failed.every(name=>path.required_no.includes(name))&&s.approved===(s.yes>=10&&!failed.length)&&
    path.needed===Math.max(0,10-s.yes)&&path.vetoed===Boolean(s.vetoes.length)&&
    typeof path.watches_only==='boolean'&&!(path.watches_only&&s.votes.some(v=>walletRoles.includes(v.agent)&&v.vote==='YES'));
}
function quorumExplanation(s){
  const path=s.vote_path;
  if(usesStrength(s)){
    if(!validStrengthPath(s))return '';
    const failed=failedRequired(s);
    const heading=s.approved?'Vote passed':failed.length?'Required checks blocked entry':'Below 10 YES votes';
    const lines=failed.map(name=>{
      const v=s.votes.find(item=>item.agent===name);
      return '<p class="quorumVeto"><b>'+esc(roleLabel(name,s))+(s.vetoes.includes(name)?' veto':' · Required')+'</b> · '+esc(blockerText(v.reason))+'</p>';
    });
    const note=path.needed?path.needed+' more YES '+(path.needed===1?'vote':'votes')+' needed for 10.':
      failed.length?'Ten votes cannot override a required NO.':'Final wallet checks still apply.';
    return '<section class="quorum"><h3>'+heading+'</h3>'+lines.join('')+'<p>'+note+'</p></section>';
  }
  if(!path||s.faults?.length||!currentRoleBallot(s)||!Array.isArray(path.missing_social))return '';
  const missing=path.missing_social;
  const social=s.votes.filter(v=>['X_SENTIMENT','TG_SCANNER'].includes(v.agent));
  const socialYes=social.filter(v=>v.vote==='YES').length;
  const gaps=social.filter(v=>v.vote==='NO'&&v.confidence===0&&s[inputFor(v.agent,s).key+'_coverage']===false);
  if(path.social_yes!==socialYes||path.other_yes!==s.yes-socialYes||
     missing.length!==gaps.length||!gaps.every(v=>missing.includes(v.agent))||
     path.needed!==Math.max(0,10-s.yes)||path.max_with_social!==s.yes+missing.length||
     path.vetoed!==Boolean(s.vetoes.length)||typeof path.watches_only!=='boolean'||
     (path.watches_only&&s.votes.some(v=>walletRoles.includes(v.agent)&&v.vote==='YES')))return '';
  const heading=!path.needed?'10-vote threshold met':path.needed===1?'One more YES needed for 10':path.needed+' more YES votes needed for 10';
  const lines=[];
  for(const v of s.votes.filter(v=>s.vetoes.includes(v.agent))){
    const why=textValue(v.reason)?blockerText(v.reason):'No reason reported';
    const brief=why.length>105?why.slice(0,102).trimEnd()+'…':why;
    lines.push('<p class="quorumVeto"><b>'+esc(roleLabel(v.agent,s))+' veto</b> · '+esc(brief)+'</p>');
  }
  if(path.watches_only)lines.push('<p><b>Watch only at review.</b> No verified wallet session. All three wallet checks voted NO, limiting the tally to 9/12.</p>');
  if(missing.length){
    const both=missing.length===2,checks=both?'X and Telegram':inputFor(missing[0],s).label;
    const short=10-path.max_with_social;
    const estimate=path.needed?' If '+(both?'both checks':'that check')+' passed, the tally would reach <b>'+path.max_with_social+'/12</b>'+(short>0?', still '+short+' short':'')+'.':'';
    lines.push('<p>Missing evidence for '+esc(checks)+'.'+estimate+'</p>');
  }
  const other=s.votes.filter(v=>v.vote==='NO'&&!s.vetoes.includes(v.agent)&&!missing.includes(v.agent)&&
    !(path.watches_only&&walletRoles.includes(v.agent))).map(v=>roleLabel(v.agent,s));
  if(other.length)lines.push('<p>'+(lines.length?'Other ':'')+'NO votes · '+esc(other.join(', '))+'</p>');
  if(!path.needed)lines.push('<p>'+(path.vetoed?'A veto blocks entry even with 10 YES votes.':'Both risk checks passed. A vote alone cannot confirm a swap.')+'</p>');
  return '<section class="quorum"><h3>'+heading+'</h3>'+lines.join('')+'</section>';
}
function voteDetails(s){
  if(!s){modal('Agent votes','<p>No saved ballot yet. Check the feed status.</p>');return}
  const earlier=legacy(s);
  const checks=s.votes.map(v=>{
    const veto=s.vetoes.includes(v.agent), positive=v.vote==='YES';
    return '<div class="voter"><div class="bar"><b>'+esc(roleLabel(v.agent,s))+'</b><span><small>'+esc(v.confidence)+'% confidence &nbsp; </small><span class="pill '+(veto?'red':positive?'green':'gray')+'">'+(veto?'Veto':positive?'Yes':'No')+'</span></span></div><p>'+esc(v.reason)+'</p></div>';
  }).join('');
  const sources=earlier?[['Creator history',coverage(s.dev_coverage)],['Social sample',coverage(s.social_coverage)]]:
    inputsFor(s).map(src=>{
      const item=evidenceFor(src,s);
      const via=src.key==='tg'?telegramSource(s):'';
      return [src.label,[src.key==='quote'&&item.state==='Complete'?'At review':item.state,via,item.detail].filter(Boolean).join(' · ')];
    });
  const evidence=grid([['Strategy',earlier?'Earlier role set':strategyName(s)],
    ...(usesStrength(s)&&num(s.market_at)?[['History cutoff',when(s.market_at,true)]]:[]),
    ['Market votes',earlier?'Earlier role set':marketCount(s)+' · '+marketReason(s)],['Token program',s.token_program||'Not reported'],['Mint checks',s.mint_check||'Not reported'],['Jupiter quote',s.quote_check||'Not reported'],...(earlier?[]:sniperDetails(s)),...sources]);
  // An archived target belongs to that review, not to today's wallet cap.
  const size=num(s.amount)&&s.amount>0?usd(s.amount):'Unpriced';
  const quorum=quorumExplanation(s);
  const note=earlier?'This earlier ballot retains the original roles. It is excluded from the current market threshold.':
    usesStrength(s)?strengthRule:'An entry needs ten YES votes, including Rug Filter and Risk Gate. Confidence describes evidence quality.';
  const passed=s.approved&&!s.entered;
  const message=passed&&quorum?'':'<p>'+esc(passed?'Only a confirmed fill establishes that the wallet traded.':'At review · '+s.action)+(quorum?'':'. '+note)+'</p>';
  const showFills=passed?'<button class="sheetAction" data-fills="open">View confirmed fills '+icon('right',14)+'</button>':'';
  const follow=matchingPass(s)?'<section id="savedPricePath" class="costReplay" aria-live="polite">Checking later prices…</section>':'';
  modal((s.symbol||'Token')+' · '+s.yes+'/12 yes','<div class="bar">'+pill(s)+'<small>'+esc(day(s.at))+' · '+esc(when(s.at,true))+'</small></div>'+
    message+quorum+historicalNotice(s)+follow+showFills+quotePreview(s)+'<div class="address">'+esc(s.mint)+'</div>'+discoveryLinks(s)+
    grid([['Price',price(s.price)],['5m price change',pct(s.change_5m)],['Liquidity',usd(s.liquidity_usd)],[s.entered?'Confirmed buy':'Screening size',size]])+
    '<h3>Evidence at review</h3>'+evidence+(earlier?'':'<p>Incomplete evidence can result in a NO. Seven market votes alone cannot authorize a trade.</p>')+publicContext(s)+'<h3>Full ballot</h3>'+(quorum?'<p>'+note+'</p>':'')+checks);
  if(follow)loadSavedPricePath(s,$('savedPricePath'));
}
function workerStatus(){
  const all=statusData.workers||{},ids=Object.keys(labels).map(name=>all[name]?.pid);
  return Object.keys(labels).map((name,i)=>{
    const r=all[name]||{};
    const valid=connected()&&Number.isInteger(r.pid)&&r.pid>0&&ids.filter(p=>p===r.pid).length===1&&['ready','voting'].includes(r.state)&&fresh(r.heartbeat,8);
    const voted=valid&&r.last_pid===r.pid&&['YES','NO'].includes(r.last_vote)&&r.ballots>0&&num(r.last_at)&&r.last_at>=r.started_at;
    return {name,i,r,valid,voted};
  });
}
function fundingText(){
  const p=book();
  if(!statusData.portfolio)return 'Checking wallet…';
  if(!p.wallet||!num(p.equity))return 'No balance reported';
  if(!balanceFresh())return 'Last known '+usd(p.equity);
  return p.funded===true?'Funded · '+usd(p.equity):'Reported · '+usd(p.equity);
}
function workerBallot({name,r,voted}){
  if(!voted||!r.last_mint||!name)return null;
  // A worker's timestamp precedes the batch result. Enforce the mint, vote,
  // current roster and time order before showing its explanation as a match.
  const exact=s=>s&&sameStrategy(s)&&!legacy(s)&&s.source==='live'&&(!r.last_source||r.last_source===s.source)&&
    s.mint===r.last_mint&&num(s.at)&&s.at>=r.last_at&&s.at-r.last_at<25&&
    s.votes?.some(v=>v.agent===name&&v.vote===r.last_vote);
  const current=inputRows().filter(exact);
  if(current.length)return current.length===1?current[0]:null;
  const saved=historyRows.filter(exact);
  return saved.length===1?saved[0]:null;
}
function roleLine(row){
  const {name,r,valid,voted}=row;
  if(!valid)return 'Current vote unverified';
  if(!voted)return 'Waiting for a vote';
  const src=inputFor(name),s=workerBallot(row);
  if(s?.vetoes?.includes(name))return 'Vetoed this candidate';
  if(s?.faults?.some(f=>f.startsWith(name+':')))return 'Vote failed · see details';
  if(src){
    const state=s?evidenceFor(src,s).state:sourceReview(src).state;
    if(state!=='Complete'&&state!=='No reviews'&&state!=='Not reported')return src.label+' · '+state;
  }
  if(walletRoles.includes(name)&&!armed())return 'Wallet · '+walletMode();
  return r.ballots+' votes this run'+(r.restarts?' · '+r.restarts+' restarts':'');
}
function drawWorkers(){
  const list=workerStatus(),n=list.filter(o=>o.valid).length;
  $('agents').textContent=n+'/12 online';
  $('workerCaption').textContent=(usesStrength()?strategyLabel()+' · ':'')+n+' of 12 online · '+list.filter(o=>o.voted).length+' current processes have voted';
  $('guardLight').classList.toggle('warn',!connected());
  $('observer').textContent=guardianLinked()&&connected()?'Guardian on':connected()?'Supervisor on':'Checking';
  if(currentView==='workers'){
    const rows=inputRows(),summary=sourceSummary(),vetoed=rows.filter(s=>s.vetoes?.length).length;
    const current=connected()&&currentScan()&&!statusData.feed_outages;
    const prefix=current?'':'Last scan · ';
    const waiting=!current?'Waiting for fresh data':statusData.phase==='scanning'?'Scanning…':'No candidates';
    $('teamFunds').textContent=fundingText();
    $('teamMode').textContent=walletMode()+' · '+entryStatus();
    $('teamEvidence').textContent=rows.length?prefix+summary.label:waiting;
    $('teamGap').textContent=summary.gaps.length&&rows.length?'Review '+summary.hint:summary.hint;
    $('teamVotes').textContent=rows.length?prefix+rows.filter(s=>s.approved===true).length+' of '+rows.length+' passed the vote':waiting;
    $('teamVeto').textContent=rows.length?vetoed+' vetoed · '+day(statusData.at)+' · '+when(statusData.at,true):'10 of 12 required';
    teams.forEach((team,i)=>$('count-'+team).textContent=list.slice(i*4,i*4+4).filter(w=>w.valid).length+'/4 online');
    for(const row of list){
      const {name,i,r,valid,voted}=row;
      let el=$('agent-'+name);
      if(!el){
        el=document.createElement('button');el.className='worker';el.dataset.worker=name;
        el.id='agent-'+name;$('team-'+teams[Math.floor(i/4)]).appendChild(el);
      }
      const state=valid?r.state==='voting'?'Voting':'Ready':!connected()?'Unverified':r.state==='starting'?'Starting':r.state==='restarting'?'Restarting':r.state==='stopped'?'Stopped':'No signal';
      const protect=vetoRoles.includes(name),no=r.last_vote==='NO';
      const veto=voted&&no&&protect&&workerBallot(row)?.vetoes?.includes(name);
      const nameplate='<span class="roleNumber">'+String(i+1).padStart(2,'0')+'</span><strong>'+esc(roleLabel(name))+'</strong>'+
        (protect?'<span class="vetoMark" role="img" aria-label="Veto power" title="Veto power">'+icon('shield',14)+'</span>':'');
      const linkedCast=Boolean(workerBallot(row));
      const result=voted&&!linkedCast?'<small>Waiting for a matching ballot</small>':voted?'<span class="pill '+(veto?'red':no?'gray':'green')+'">'+(veto?'Veto':no?'No':'Yes')+'</span><b>'+
        (r.last_symbol?tokenName({symbol:r.last_symbol}):'Last vote')+'</b><time>'+esc(when(r.last_at,true))+'</time>':'<small>'+esc(roleLine(row))+'</small>';
      el.innerHTML='<div class="bar"><div class="roleName">'+nameplate+'</div><span class="processState '+(valid?'pos':'caution')+'">'+state+'</span></div>'+
        '<div class="bar workerLine"><span>PID '+esc(r.pid||'—')+'</span><span>Pulse '+(num(r.heartbeat)?Math.max(0,age(r.heartbeat))+'s ago':'—')+'</span></div>'+
        '<div class="bar lastCast">'+result+'</div><small class="roleDetail">'+esc(voted?roleLine(row):'Votes this run · '+(r.ballots||0))+'</small>';
    }
  }
  return n;
}
function openWorker(name){
  const row=workerStatus().find(x=>x.name===name);if(!row)return;
  const {r,valid}=row;
  const s=workerBallot(row),src=inputFor(name);
  const vote=s?.votes.find(v=>v.agent===name);
  modal(roleLabel(name),'<p>'+esc(src?.rolling?src.tip:purpose[name])+'</p>'+grid([['Process',valid?'Online':'Not verified'],['Process ID',r.pid||'—'],['Heartbeat',when(r.heartbeat,true)],['Started',when(r.started_at,true)],['Votes this run',r.ballots||0],['Restarts',r.restarts||0],['Errors',r.errors||0],['Veto power',vetoRoles.includes(name)?'Yes':'No'],...(usesStrength()?[['Required for entry',strengthRequired.includes(name)?'Yes':'No']]:[])])+
    (walletRoles.includes(name)?'<p>'+esc(walletBlocker())+'</p>':'')+
    (vote?'<h3>'+tokenName(s)+' · '+esc(vote.vote)+'</h3><p>'+esc(vote.reason)+'</p>'+decisionCard(s):'<p>No linked ballot from the current process.</p>')+
    (src?'<button class="sheetAction" data-evidence="'+src.key+'">'+src.label+' evidence '+icon('right')+'</button>':''));
}
// Only describe visible entry prerequisites. The separate signer makes the final decision.
function entryHold(){
  const p=book(),s=statusData;
  if(p.positions?.length>=3)return 'All three position slots are occupied.';
  if(!num(p.cash))return 'Waiting for a verified USDC balance.';
  if(p.cash===0)return 'The reported USDC balance is zero.';
  if(p.cash<riskLimits().min_entry||num(p.cash_usd)&&p.cash_usd<riskLimits().min_entry)return 'Available cash is below the minimum entry.';
  if(!fresh(supervisor.at,10)||s.phase!=='watching'||!fresh(s.at,30))return 'Waiting for a fresh completed scan.';
  if(!workerStatus().every(worker=>worker.valid)||guarded()&&supervisor.online!==12)return 'Waiting for 12 healthy voters.';
  if(s.feed_outages||s.risk_outage||s.fault_streak)return 'Waiting for fresh market and risk checks.';
  if(['SOL','BTC'].some(sym=>!['Kraken','Coinbase'].includes(s.sources?.[sym])))return 'Waiting for confirmed BTC and SOL prices in USD.';
  return '';
}
function entryStatus(){
  const mode=walletMode();
  if(mode==='Watch only')return book().pending?'Receipt pending':'Swaps off';
  if(mode==='Automatic swaps')return entryHold()?'Entries waiting':'Ready for review';
  if(mode==='Auto · waiting')return book().pending?'Receipt pending':'Entries waiting';
  if(mode==='Stops only'||mode==='Paused')return 'Entries paused';
  return 'Checking access';
}
function walletBlocker(){
  const p=book();
  if(priorBudget())return 'Prior budget snapshot. Check the local signer before relying on these figures.';
  if(invalidRisk())return unverifiedRisk;
  if(p.pending)return 'Waiting for a transaction receipt. Verify the outcome before retrying.';
  if(noExits())return 'Positions may still be open. Automatic exits are off.';
  if(!connected())return 'Check the scanner and the wallet window before relying on this status.';
  if(!strategyMatches())return 'Voting strategy unverified. Check the session in the local signer.';
  if(walletMode()==='Verify wallet')return 'Wallet authorization is unverified. Check the local signer.';
  if(!p.wallet)return 'Watch only. No wallet balance has been reported. A local balance preview does not authorize swaps.';
  if(p.authorized===false)return 'Watch only. No signing session is authorized.';
  if(stoppedForLoss())return protective()?'Only hard and trailing stops are enabled. Entries are paused.':stopsPolicy()?'Trading paused. Protective stops are not confirmed active.':'All swaps are frozen, including exits.';
  if(belowFloor())return 'Last equity was below '+floor+'. Verify the drawdown halt in the local signer.';
  if(!balanceFresh())return 'Balances are out of date. Verify the local wallet session.';
  if(p.stale?.length)return 'A current mark is missing. Entries are blocked.';
  if(num(capAtMark())&&capAtMark()<riskLimits().min_entry)return 'The current cap is below the minimum entry. No new entry fits.';
  if(!armed())return 'Waiting for wallet checks.';
  return 'Authorized. '+(entryHold()||(usesStrength()?strengthRule:'Entries are eligible for review. Each buy still needs 10 votes, both risk approvals and final wallet checks.'));
}
function openWallet(){
  const p=book();
  const feeCheck=hasConnection?'<p><a href="/funding" target="_blank" rel="noopener noreferrer">Check Binance fees against $10</a> · Local calculator, no transfers</p>':
    '<p>Local calculator offline. Count Binance fees and SOL toward the '+ceiling+' total. Both profiles require enough net USDC and SOL after fees.</p>';
  const choice=noPause()?'<p><strong>'+lossWarning+'</strong> The order range uses 5–10% of the original net balance, rounded inward to cents. The total cost of an entry also cannot exceed 10% of current equity.</p>':
    '<p><strong>Option 1 · Fixed.</strong> Initial equity must be '+floor+'–'+ceiling+'. A withdrawal can trigger the '+floor+' pause.</p>';
  const setup=debits()+feeCheck+'<h3>Keep control of your wallet</h3><ol class="setupList">'+
    '<li>Run <strong>Wallet Setup.cmd</strong> in private. Save the 24 recovery words offline. Never paste them, your passphrase or a private key into this chat.</li>'+
    '<li>Keep the wallet empty while you run <strong>Verify Recovery.cmd</strong>, match the public address independently and arrange a signing code review.</li>'+
    '<li><strong>Wallet Balance.cmd</strong> and the first approval preview show balances only in the local window. Neither authorizes a swap. '+assetRule+'</li>'+
    '<li>Both profiles require at least 0.01 SOL net for fees and enough USDC for an entry. The '+ceiling+' total includes SOL and fees. '+costWarning+'</li></ol>'+
    '<h3>Local approval</h3>'+choice+
    '<p>For a new wallet, option 2 in <strong>Start Swaps.cmd</strong> uses the net balance. The fixed startup minimum does not apply. It requires explicit <strong>NO PAUSE</strong> confirmation locally. '+(noPause()?'':lossWarning)+'</p>'+
    '<p>If you choose to authorize swaps, enter the <strong>complete confirmation line</strong> exactly as displayed in the private terminal. Keep it out of chat. Press Enter on an empty line to cancel.</p>'+
    '<p>The first confirmed profile stays with the wallet. Each new session needs fresh approval. Keep the signer window open for entries and exits.</p>'+
    '<p>Funding the wallet or opening this dashboard never starts trading. Local approval can authorize multiple real swaps. <strong>Stop Swaps.cmd</strong> requests a stop. Existing positions and pending transactions remain.</p>'+
    '<h3>Withdrawals</h3><p>Pip has no withdrawal control. Stop the signer and check pending transactions before managing funds in a compatible wallet. Confirm the exchange accepts the exact asset and network. Never use a token mint as a deposit address.</p>'+
    '<p>Additional deposits do not restore the original trading limit. Keep separate transfer receipts. <strong>Export Ledger.cmd</strong> saves the available finalized transaction records locally.</p>';
  const current=balanceFresh();
  const sol=Number.isInteger(p.lamports)?(p.lamports/1e9).toLocaleString('en-US',{maximumFractionDigits:9})+' SOL':'—';
  modal('Wallet status',grid([['Mode',walletMode()],['Entry checks',entryStatus()],['Risk profile',profileName()],['Wallet',p.wallet||'Not reported'],['Total budget limit',ceiling],[current?'Available USDC':'Last known USDC',usdc(p.cash)],[current?'Fee reserve':'Last known reserve',sol],['Cash value in USD',usd(p.cash_usd)],['Last update',when(p.as_of,true)]])+'<p><strong>'+esc(walletBlocker())+'</strong></p>'+setup);
}
function walletMode(){
  if(!statusData.portfolio)return 'Checking';
  if(priorBudget())return 'Verify budget';
  if(invalidRisk())return 'Verify risk';
  if(!connected())return book().authorized?'Verify wallet':'Checking';
  if(!strategyMatches())return 'Verify wallet';
  if(book().authorized===false){
    const conflict=book().armed||stoppedForLoss()&&book().protective_stops_active;
    return conflict?'Verify wallet':'Watch only';
  }
  if(!sessionFresh()||!book().wallet)return 'Verify wallet';
  if(stoppedForLoss())return protective()?'Stops only':'Paused';
  if(belowFloor())return 'Verify halt';
  return armed()?'Automatic swaps':'Auto · waiting';
}
function armed(){
  const p=book(),r=riskLimits();
  if(!strategyMatches()||!r||noPause()&&(!num(capAtMark())||capAtMark()<r.min_entry))return false;
  return Boolean(p.wallet)&&sessionFresh()&&p.funded===true&&num(p.equity)&&p.equity>0&&p.equity>=r.floor&&
    !stoppedForLoss()&&p.armed===true&&p.pending===false&&Array.isArray(p.stale)&&!p.stale.length&&
    (p.halt_until===undefined||p.halt_until===0)&&
    (p.protective_stops_active===undefined||p.protective_stops_active===false)&&
    Array.isArray(p.positions)&&p.positions.every(pos=>pos&&(pos.stale===undefined||pos.stale===false));
}

function laterQuotes(current){
  const info=$('laterIntro'),box=$('laterStats');
  if(!info||!box)return;
  const section=info.closest?.('section');
  if(section)section.hidden=usesStrength();
  if(usesStrength())return;
  const d=riskLimits()&&statusData.followups;
  $('laterSession').textContent=current?'This scanner run':'Last available update';
  box.hidden=true;
  const valid=x=>x&&Number.isInteger(x.due)&&x.due>=0&&x.due<=d.tokens&&
    Number.isInteger(x.matched)&&x.matched>=0&&x.matched<=x.due&&
    Number.isInteger(x.higher)&&x.higher>=0&&x.higher<=x.matched&&
    (x.matched?num(x.median_move_pct)&&x.median_move_pct>=-100:x.median_move_pct===null);
  if(!d||!Number.isInteger(d.tokens)||d.tokens<1||d.tokens>512||!Number.isInteger(d.approvals)||
     d.approvals<0||d.approvals>d.tokens||!num(d.median_gap_pct)||d.median_gap_pct>100||
     !valid(d.five)||!valid(d.fifteen)||d.fifteen.due>d.five.due){
    info.textContent='Waiting for a wallet-sized review with both risk approvals and a two-way quote.';
    return;
  }
  info.textContent=d.tokens+(d.tokens===1?' token':' tokens')+' passed sizing and both risk checks with a two-way quote. '+
    d.approvals+' passed the vote at their first qualifying review. Later price changes are observations only.';
  $('laterGap').textContent=pct(d.median_gap_pct);
  for(const [id,x] of [['laterFive',d.five],['laterFifteen',d.fifteen]]){
    $(id).textContent=x.matched?pct(x.median_move_pct)+' median':x.due?'No price':'Waiting';
    $(id+'Count').textContent=x.due?x.matched+' of '+x.due+' due matched'+
      (x.matched?' · '+x.higher+' higher':'')+(x.matched<x.due?' · '+(x.due-x.matched)+' unknown':''):
      'No completed observation windows yet';
  }
  box.hidden=false;
}
function drawChecks(){
  if(currentView!=='checks')return;
  if($('screenRule'))$('screenRule').textContent=usesStrength()?strengthScreen:'At least seven of nine market checks must pass, including Rug Filter and Risk Gate. Size Calc, Sniper and Exit Manager also need a wallet. Entry requires 10 of 12 YES votes.';
  const list=workerStatus(),rows=scans(),p=book(),feeds=statusData.sources||{};
  const live=list.filter(o=>o.valid).length, cast=list.filter(o=>o.voted).length;
  const current=connected()&&currentScan();
  laterQuotes(current);
  const badge=(id,label,ok)=>{
    $(id).textContent=label;
    $(id).className=ok?'pos':'caution';
  };
  $('checkedAt').textContent=(current?'Latest scan ':'Last available scan ')+when(statusData.at,true)+' · '+day(statusData.at);
  badge('guardianStatus',guardianLinked()?'Monitoring':guardianLive()?'Reconnecting':guardian.state==='restarting'&&fresh(guardian.at)&&hasConnection?'Restarting':'Unverified',guardianLinked());
  $('guardianInfo').textContent=guardianLinked()?'Supervisor restarts '+(guardian.restarts??'—')+' · Scanner restarts '+(supervisor.restarts??'—'):guarded()?'Check the supervisor heartbeat and local process.':'No matching Guardian report.';
  const agreed=!guarded()||supervisor.online===live;
  badge('processStatus',live+'/12 online',live===12&&agreed&&current);
  $('processInfo').textContent=cast+'/12 current processes have returned a vote'+
    (agreed?'':' · Supervisor count unconfirmed');
  badge('sessionStatus',walletMode(),armed()&&!entryHold());
  $('sessionInfo').textContent=(p.wallet?fundingText()+'. ':'')+walletBlocker()+(hasDebit()?' External debits '+usd(p.external_debits_usd)+'.':'');
  $('haltStatus').textContent=profileName()+'. '+breakerPolicy()+(stoppedForLoss()?' Next eligibility check '+day(p.halt_until)+' at '+when(p.halt_until)+'.':'')+' '+costWarning;
  const summary=sourceSummary();
  const screened=inputRows(),quotes=quoteReviewInfo(statusData,screened,current);
  $('coverageCaption').textContent=summary.label+(screened.length?' complete. Six checks per token. Each row counts tokens with enough data.':' · Waiting for live candidates.');
  const counts='<div class="evidenceTotals"><span class="'+(cast===12&&current&&!statusData.risk_outage?'ready':'caution')+'"><b>'+cast+'/12</b> voters reporting</span>'+
    '<span><b>'+screened.length+'</b> '+(screened.length===1?'token':'tokens')+' reviewed</span></div>';
  const cards=summary.items.map(item=>{
    const {src,count,total}=item,state=src.key==='quote'?quotes.label:item.state;
    return '<button class="sourceRow" data-evidence="'+src.key+'"><span><b>'+src.label+'</b><small>'+esc(evidenceHint(item,screened))+'</small></span>'+
    '<span class="sourceCount">'+(total?count+'/'+total:'—')+'</span><span class="pill '+stateTone(state)+'">'+state+'</span>'+icon('right',14)+'</button>';
  }).join('');
  const services=['Jupiter','GMGN','Solana mint','RugCheck'].map(k=>[k==='GMGN'?'GMGN · optional':k,textValue(feeds[k])||'Not reported']);
  if(quotes.detail)services.push(['RugCheck detail',quotes.detail]);
  for(const label of ['Pool search','Flow search','Trade samples','Sniper entry','Scan timing'])if(textValue(feeds[label]))services.push([label,feeds[label]]);
  const readers=usesStrength()?[]:connectionRows(feeds);
  const growthNote=textValue(feeds['Telegram growth'])?
    '<p>Public member counts need no invite. They cannot prove buying or replace opt-in posts.</p>':'';
  const quoteNote='<p id="quoteMonitor"><strong>Entry/exit at review</strong> · '+esc(quotes.note)+' Quote checks do not authorize a trade.</p>';
  const detail=counts+cards+quoteNote+(readers.length?'<h3 class="serviceHeading">Social connections</h3>'+grid(readers)+growthNote:'')+
    '<h3 class="serviceHeading">Market services</h3>'+grid(services)+
    (textValue(feeds['Pool search'])?'<p>Direct USDC pools may need fewer accounts. Recent rejections can wait while other tokens get a turn. Every trade still needs both a buy and a sell quote.</p>':'');
  if($('evidenceChecks').dataset.last!==detail){
    $('evidenceChecks').innerHTML=detail;
    $('evidenceChecks').dataset.last=detail;
  }
  const signal=(statusData.run_id||'')+'-'+statusData.at+'-'+invalidRisk()+'-'+statusData.roster;
  if($('marketChecks').dataset.scan!==signal){
    $('marketChecks').innerHTML=rows.map(s=>{
      const met=s.market_screen?.met===true,veto=s.market_screen?.vetoes?.length;
      const color=veto?'red':met?'green':'gray',label=veto?'Veto':met?'Met':!num(s.market_screen?.yes)?'Unknown':marketReason(s)==='Below market threshold'?'Below':'Blocked';
      return '<button class="scanRow" data-scan="'+remember(s)+'">'+token(s)+'<span class="tally">'+marketCount(s)+' yes</span><span class="pill '+color+'">'+label+'</span>'+icon('right')+'</button>';
    }).join('')||'<div class="empty">No recent market votes</div>';
    $('marketChecks').dataset.scan=signal;
  }
  const recent=historyRows.filter(s=>!legacy(s)&&sameStrategy(s)),met=recent.filter(s=>s.market_screen?.met===true).length;
  $('checkTotal').textContent=recent.length?met+' of the last '+recent.length+(recent.length===1?' review':' reviews')+' met the market threshold. This count includes repeat scans and does not indicate trade approval.':'Waiting for recorded decisions from the current roles.';
}

function openPanel(which){
  const p=book(),agents=statusData.agents||{},n=totals();
  if(which==='wallet'||which==='portfolio'&&!num(p.equity)){openWallet();return}
  if(which==='risk'){
    if(!riskLimits()){modal('Risk limits','<p>'+unverifiedRisk+'</p>');return}
    const policies=awaitingProfile()?[['Net balance','5–10% of first net value · No account pause'],['Fixed limits','$0.50–$1.00 · Pause below '+floor]]:
      noPause()?[['Account drawdown pause','Off'],['First net balance',usd(p.capital)]]:
      [['Drawdown policy',stopsPolicy()?'Protective stops only':'Freeze all swaps'],['Stops during a halt',protective()?'Active':stopsPolicy()?'Not active':'Disabled']];
    const details=awaitingProfile()?'The first wallet approval sets the profile. An $8 net start would allow a $0.40 minimum and $0.80 maximum total cost.':
      noPause()?'The original net balance sets the 5–10% range. The minimum rounds up and the maximum rounds down to cents.':'The pause renews if equity stays below the floor.';
    modal('Risk limits','<p>Live swaps can lose money. An approved vote still needs a connected wallet, a valid route and a current quote.</p>'+grid([
      ['Wallet session',walletMode()],['Risk profile',profileName()],...policies,
      ['Starting budget limit',ceiling+' including SOL and fees'],['Entry with costs',awaitingProfile()?'Up to 10% of current equity':ticket()+', up to 10% of equity'],
      ['Cap at last mark',usd(capAtMark())],['Open positions','3 at a time'],['Consensus',usesStrength()?strengthRule:'10 of 12, both vetoes clear'],
      ['Veto agents','Rug Filter and Risk Gate'],['Pool depth','At least $25,000'],['Pool age','At least 10 minutes'],
      ['LP lock','At least 99% confirmed'],['Holder concentration','10% largest, 40% top ten'],
      ['Price impact','1% maximum per side'],['Slippage','Up to 0.75% per side'],['Hard stop','−15% marked value vs. entry cost'],
      ['Take profits','Half at +20%, half the rest at +40%'],['Trailing stop','10% off high after first take profit']
    ])+'<p>'+details+' '+costWarning+'</p><p>'+breakerPolicy()+' A fast move, missing route or offline signer may prevent an exit or produce a larger loss.</p>');
  }else if(which==='portfolio'){
    const rows=(p.positions||[]).map(r=>'<h3>'+tokenName(r)+(r.stale?' · stale':'')+'</h3>'+grid([['Entry',price(r.entry)],['Latest price',price(r.price)],['Cost basis',usd(r.cost)],['Market value',usd(r.value)],['Open P&L',signedPnl(r.pnl)],['Profit tiers taken',r.tier]])).join('');
    const net=tradingResult(p);
    modal('Wallet portfolio',grid([[balanceFresh()?'Risk equity':'Last known equity',usd(p.equity)],
      [balanceFresh()?'Available USDC':'Last known USDC',usdc(p.cash)],['Cash value in USD',usd(p.cash_usd)],
      [balanceFresh()?'SOL balance':'Last known SOL',solBalance(p)],
      ['SOL value in USD',solBalance(p)!=='—'&&num(p.sol_price)&&p.sol_price>0?usd(p.sol_price*p.lamports/1e9):'—'],
      [pnlTitle(p),signedPnl(net)],['Realized P&L',signedPnl(p.realized)],['Unrealized P&L',signedPnl(p.unrealized)],
      ['Entries in history',(p.history||[]).filter(f=>f.action==='BUY').length],['Positions',(p.positions||[]).length+' / 3']])+
      debits()+(noExits()?'<p><strong>Automatic exits are off.</strong> Open positions can still lose value.</p>':'')+
      (rows||'<p>No open positions.</p>')+'<p>'+(holdingsOnly(p)?markNote:'Open positions are marked to market. Only finalized transactions count as fills.')+'</p>');
  }else if(which==='sources'){
    if(usesStrength()){
      modal('Data connections','<h3>Strength and pool stability</h3><p>'+strengthRule+'</p><p>Each check uses separate public readings from the same pool over the last hour. Select a check to see what each voter observed.</p>'+
        grid(strengthInputs.slice(0,3).map(src=>[src.label,src.tip]))+'<h3>Market services</h3>'+grid(Object.entries(statusData.sources||{})));
      return;
    }
    modal('Data connections','<h3>Jupiter</h3><p>Market research uses public prices and token data. An indicative quote cannot authorize a swap. Real execution requires a verified signing session and separate route checks.</p><h3>GMGN · optional</h3><p>The free tier may require <strong>$100 held at GMGN</strong>, even for reading. Those funds are separate from the trading wallet. Jupiter quotes and public scanning work without a GMGN key.</p><p>If key issuance is blocked, leave GMGN off. Its holding requirement exceeds the '+ceiling+' budget. No transfer is needed for public scanning.</p><p>If you already have a query key, run <strong>Connect GMGN.cmd</strong> privately to configure query access. Keep your credentials out of this dashboard and chat. Never give trading permissions or wallet recovery words to a research feed.</p><h3>Evidence needed for a vote</h3><p>Dev Check needs a verified launch history. X Sentiment and TG Scanner each evaluate two five-minute windows independently. Use <strong>Connect Social.cmd</strong> for optional free setup. Fresh local exports can provide evidence. Public profiles help you find a source, but a link cannot count as activity. No paid X access is required.</p><p>See <b>docs/GMGN.md</b> and <b>docs/EVIDENCE.md</b> for local setup and costs. This page is read-only.</p>'+grid(Object.entries(statusData.sources||{})));
  }else if(which==='system'){
    const checked=workerStatus();
    modal('System status',grid([['Guardian',guardianLinked()?'Monitoring':guardianLive()?'Waiting for matching supervisor':'Unverified'],['Guardian heartbeat',when(guardian.at,true)],['Supervisor restarts',guardian.restarts??'—'],['Supervisor',supervisorLive()?'Online':'Check connection'],['Latest signal',supervisor.message||'Waiting'],['Supervisor heartbeat',when(supervisor.at,true)],['Scanner restarts',supervisor.restarts??'—'],['Voter heartbeats',checked.filter(r=>r.valid).length+' of 12'],['Current processes voted',checked.filter(r=>r.voted).length+' of 12'],['Scan interval',scanIntervalLabel()],['Position checks',p.pending?'Waiting for receipt':sessionFresh()?'See signer window':p.authorized?'Unverified':'Off'],['Scan cycles',statusData.cycle||0],['Live reviews',n.scans||0],['Consensus passed',n.approved||0],['Vetoes',n.vetoes||0],['Voter restarts',supervisor.voter_restarts||0],['Wallet',walletMode()],['Errors',n.errors||0]])+'<p>Guardian can restart the local scanner and supervisor while this computer is awake. A restart cannot unlock a wallet. No messages are sent to chat.</p><button class="sheetAction" data-view="checks">See all checks '+icon('right')+'</button><h3>Data sources</h3>'+grid(Object.entries(statusData.sources||{}))+'<p>Unavailable data gives no support to a vote. This dashboard is local and read-only.</p>');
  }else if(which==='voters'){
    const rows=scans().map(scanRow).join('');
    modal('12 voting agents','<h3>'+strategyLabel()+'</h3><p>'+(usesStrength()?strengthRule:'At least ten agents must say yes. Rug Filter and Risk Gate can veto any candidate.')+' The supervisor checks their health and has no vote.</p>'+(!armed()?'<p>'+voteLimit+'</p>':'')+rows+'<h3>Replies this run</h3>'+grid(Object.keys(labels).map(name=>[roleLabel(name),(agents[name]?.ok||0)+' replies · '+(agents[name]?.faults||0)+' errors']))+'<p>These totals include explicit NO votes when evidence is missing. See Agents for current process IDs and heartbeats.</p>');
  }
}
function scanRow(s){
  return '<button class="scanRow" data-scan="'+remember(s)+'">'+token(s)+'<span class="tally">'+esc(s.yes)+'/12 yes</span>'+pill(s)+icon('right')+'</button>';
}
function decisionCard(s){
  const parts=s.votes.map(v=>'<i class="'+(v.vote==='YES'?'yes':s.vetoes.includes(v.agent)?'veto':'')+'"></i>').join('');
  const note=s.vetoes.length?s.vetoes.map(a=>roleLabel(a,s)).join(' + ')+' veto':s.entered?usd(s.amount)+' buy':s.approved?'Vote passed · Check confirmed fills':s.yes>=10?'A required vote did not pass':'Needed 10 yes votes';
  return '<button class="verdict" data-scan="'+remember(s)+'"><div class="bar">'+token(s)+pill(s)+'</div><div class="parts">'+parts+'</div><div class="bar"><b>'+esc(s.yes)+'/12 yes</b><span class="link">View votes '+icon('right',13)+'</span></div><p>'+esc(note)+(num(s.market_screen?.yes)?' · Market votes '+marketCount(s):'')+'</p></button>';
}
function blockerText(reason){
  if(typeof reason!=='string'||!reason.trim())return 'Required evidence missing';
  const route=/^(entry|exit) unsupported (SOL bridge|intermediate asset)$/.exec(reason);
  if(!route)return reason;
  return 'The '+(route[1]==='entry'?'buy':'sell')+' route needs '+
    (route[2]==='SOL bridge'?'an unsupported swap through SOL.':'an unsupported intermediate token.');
}
function compactReason(s){
  if(s.entered)return 'I opened a '+usd(s.amount)+' position in <b>'+tokenName(s)+'</b>. Both risk checks passed.';
  if(s.faults?.length)return 'A voter failed while checking <b>'+tokenName(s)+'</b>. Entry blocked.';
  if(s.vetoes?.length){
    const agent=s.vetoes[0],why=blockerText(s.votes.find(v=>v.agent===agent)?.reason);
    return 'I skipped <b>'+tokenName(s)+'</b>. '+esc(roleLabel(agent,s))+' · '+esc(why.split(', ').slice(0,2).join(', '));
  }
  if(s.approved){
    const block=archivedCheck(s);
    const pass='<b>'+tokenName(s)+'</b> cleared the vote with '+esc(s.yes)+'/12. ';
    if(block)return pass+esc(block.title)+'. '+esc(block.detail)+' No order was sent on that check.';
    const noFills=book().wallet&&Array.isArray(book().history)&&!book().history.length&&book().pending===false&&num(book().as_of)&&book().as_of>=s.at;
    const replay=recordedCosts(s);
    return pass+(noFills?'The wallet has no confirmed fills. ':'The vote alone cannot confirm a purchase. ')+
      (replay?esc(replay.sentence)+' ':'')+'No wallet reason is linked to this vote. See History → Confirmed fills.';
  }
  if(usesStrength(s)&&validStrengthPath(s)&&failedRequired(s).length){
    const first=failedRequired(s)[0],v=s.votes.find(item=>item.agent===first);
    return '<b>'+tokenName(s)+'</b> got '+s.yes+'/12. Required check failed · '+esc(roleLabel(first,s))+'. '+esc(blockerText(v.reason));
  }
  const no=s.votes.filter(v=>v.vote==='NO').map(v=>roleLabel(v.agent,s));
  if(!armed())return '<b>'+tokenName(s)+'</b> got '+esc(s.yes)+' of 12 yes votes. '+(no.length>3?esc(no[0])+' voted no. ':'Both risk checks cleared. ')+(stoppedForLoss()?'Entries are paused.':book().authorized?'Waiting for wallet checks.':'Swaps are off.');
  return '<b>'+tokenName(s)+'</b> got '+esc(s.yes)+' of 12 votes. I need 10 to enter. '+(no.length?'No support from '+esc(no.slice(0,2).join(' or '))+(no.length>2?' and '+(no.length-2)+' others':'')+'.':'');
}
// This is a view of recent ballots only. Never use a previous result as a vote.
let lastReview=null;
function rejectedReview(s){
  return s?.source==='live'&&typeof s.mint==='string'&&s.mint.length>0&&
    Number.isSafeInteger(s.cycle)&&s.cycle>0&&num(s.at)&&s.at>0&&
    s.approved===false&&s.entered===false&&!s.faults?.length&&
    currentRoleBallot(s)&&(usesStrength(s)?validStrengthPath(s):s.yes<10||s.vetoes.length>0);
}
function recheck(s){
  if(!rejectedReview(s))return '';
  // The history endpoint retains up to 80 reviews. It can include the current
  // scan, duplicate records or a newer scan if the two requests overlapped.
  const saved=new Map();
  for(const row of historyRows){
    if(row?.source==='live'&&row.mint===s.mint&&Number.isSafeInteger(row.cycle)&&
       row.cycle<s.cycle&&num(row.at)&&row.at<s.at&&!saved.has(row.cycle))saved.set(row.cycle,row);
  }
  if(lastReview&&lastReview.run===statusData.run_id&&lastReview.cycle===s.cycle-1){
    const prior=lastReview.rows.find(r=>r.mint===s.mint&&r.at<s.at);
    if(prior)saved.set(prior.cycle,prior);
  }
  const earlier=[];
  for(const row of [...saved.values()].sort((a,b)=>b.cycle-a.cycle)){
    if(!rejectedReview(row)||!sameStrategy(row,s))break; // New streak after an approval, error or role change.
    earlier.push(row);
  }
  const prev=earlier[0];
  if(!prev)return '';
  const best=Math.max(s.yes,...earlier.map(r=>r.yes));
  const yesSet=r=>r.votes.filter(v=>v.vote==='YES').map(v=>v.agent).sort().join(',');
  const change=s.yes!==prev.yes?'Previously '+prev.yes+'/12':
    yesSet(s)===yesSet(prev)?'Votes unchanged':'Different voters backed it';
  const blockers=r=>r.votes.filter(v=>r.vetoes.length?r.vetoes.includes(v.agent):v.vote==='NO')
    .map(v=>roleLabel(v.agent,r)+' · '+blockerText(v.reason));
  const why=blockers(s),before=blockers(prev);
  const same=why.length===before.length&&why.every(detail=>before.includes(detail))&&
    Boolean(s.vetoes.length)===Boolean(prev.vetoes.length);
  return '<b>Recheck · '+tokenName(s)+'</b> · '+(s.vetoes.length?'Vetoed':'Rejected')+
    '<br><b>'+s.yes+'/12 yes</b> · Best '+best+'/12 in '+(earlier.length+1)+' recent checks'+
    '<br>'+change+' · '+(same?'Same reason':'Reason changed')+'<br>'+
    (s.vetoes.length?why.map(esc).join('<br>'):usesStrength(s)&&failedRequired(s).length?
      'Required NO · '+esc(failedRequired(s).map(n=>roleLabel(n,s)).join(', ')):
      'Needs 10 yes votes. '+esc(why.find(d=>!before.includes(d))||why[0]));
}
function bottom(){return $('flow').scrollHeight-$('flow').scrollTop-$('flow').clientHeight<55}
function scrollEnd(){const box=$('flow');box.scrollTop=box.scrollHeight;$('jump').hidden=true}
function message(html,at,card='',me=false,replaceLast=null){
  const scroll=bottom()||me, holder=$('messages');
  const reuse=replaceLast&&holder.lastElementChild===replaceLast&&!replaceLast.contains(document.activeElement);
  const node=reuse?replaceLast:document.createElement('div');
  const body='<div class="bubble">'+html+'</div>';
  node.className='message'+(me?' me':'');
  node.innerHTML=me?body:'<span class="bot tiny"><span class="eyes"><i></i><i></i></span></span><div class="speech"><div class="meta"><strong>Pip</strong><time>'+esc(when(at))+'</time></div>'+body+card+'</div>';
  if(!reuse)holder.appendChild(node);
  while(holder.children.length>60)holder.firstElementChild.remove();
  if(scroll)scrollEnd();else $('jump').hidden=false;
  return node;
}
function summary(){
  const p=book(), t=totals();
  if(priorBudget())return 'The last account snapshot used a different budget. Verify the signer locally.';
  if(invalidRisk())return unverifiedRisk;
  if(!num(p.equity)||!p.wallet)return 'I’ve completed <b>'+esc(t.scans||0)+' reviews</b> on live feeds. The '+ceiling+' budget includes SOL and fees. No funds have been verified here. The local preview stays in the signer window.';
  const debit=hasDebit()?' External debits of '+usd(p.external_debits_usd)+' reduce equity and are excluded from trading P&amp;L.':'';
  return (balanceFresh()?'Wallet equity is ':'Last known wallet equity was ')+'<b>'+usd(p.equity)+'</b>. '+esc(pnlTitle(p))+' '+signedPnl(tradingResult(p))+'.'+debit+' '+
    (holdingsOnly(p)?markNote:(p.positions?.length||0)+' of 3 slots are in use.');
}
// A wallet can be authorized or disarmed while the same market ballot remains onscreen.
let lastSession='',lastPanelState='';
function syncSession(){
  const p=book(),mode=walletMode(),entries=entryStatus();
  const key=[mode,p.authorized,p.pending,statusData.roster,p.entry_strategy].join('|'),panelKey=key+'|'+entries;
  if(panelKey!==lastPanelState&&$('sheet').open){
    const panels={'Wallet status':'wallet','Risk limits':'risk','System status':'system','12 voting agents':'voters'};
    const panel=panels[$('modalTitle').textContent];
    if(panel){
      const scroll=$('sheet').scrollTop;
      openPanel(panel);
      $('sheet').scrollTop=scroll;
    }
  }
  lastPanelState=panelKey;
  if(!conversationStarted||lastSession===key)return;
  lastSession=key;
  const note=mode==='Automatic swaps'?'The wallet is authorized. A vote alone cannot execute a swap. See Checks for current entry requirements.':
    mode==='Watch only'?'Automatic swaps are off. The agents can still vote.'+(p.pending?' A submitted transaction may still settle.':''):
    mode==='Auto · waiting'?'The wallet is authorized. '+walletBlocker():walletBlocker();
  message('<b>'+esc(mode)+'</b> · '+esc(note),Date.now()/1000);
}
function updateChat(){
  const rows=scans(),p=book(), at=statusData.at;
  if(!at||!connected()||!riskLimits())return;
  const first=!conversationStarted;
  if(first){
    const stamp=document.createElement('div');stamp.className='stamp';stamp.textContent=day(at)+' · Solana market';$('messages').appendChild(stamp);
    conversationStarted=true;
  }
  syncSession();
  const fills=p.history||[];
  const index=fills.findIndex(f=>f.fill_id===lastFill);
  if(!first)for(const f of fills.slice(index===-1?-3:index+1)){
    if(f.action==='BUY'){
      const value=num(f.usdc_raw)?usdc(f.usdc_raw/1e6)+' USDC':usd(f.amount)+' equivalent';
      message('Confirmed buy · <b>'+tokenName(f)+'</b> · '+value+'.',f.at);
    }
    else message('Confirmed exit on <b>'+tokenName(f)+'</b> · '+esc(f.action.replaceAll('_',' '))+' · '+signedPnl(f.pnl)+' realized.',f.at);
  }
  if(fills.length)lastFill=fills.at(-1).fill_id;
  // Wallet notices and finalized fills above must survive stale or repeated scans.
  if(!currentScan()||statusData.phase!=='watching'||rows.some(r=>r.cycle!==statusData.cycle||
    !fresh(r.at,(statusData.interval||60)+65)||r.at>at))return;
  const batch=statusData.run_id+':'+statusData.cycle+':'+statusData.roster;
  if(lastCycle===batch||lastReview?.run===statusData.run_id&&
     (statusData.cycle<=lastReview.cycle||at<lastReview.at))return;
  lastCycle=batch;
  if(!rows.length){message('There are no fresh live candidates. I’m checking the feed again before considering an entry.',at);return}
  const count=rows.filter(r=>Array.isArray(r.vetoes)&&r.vetoes.length).length;
  const lead=rows.find(r=>r.entered)||rows.find(r=>r.approved)||rows.find(r=>r.faults?.length)||
    rows.reduce((a,b)=>a.yes>=b.yes?a:b);
  let intro='I reviewed <b>'+rows.length+(rows.length===1?' candidate':' candidates')+'</b>. ';
  const allClear=rows.every(r=>currentRoleBallot(r)&&Array.isArray(r.faults)&&!r.faults.length&&
    r.vote_path?.vetoed===false&&quorumExplanation(r));
  intro+=count?count+(count===1?' was vetoed. ':' were vetoed. '):allClear?'Both risk checks cleared on all of them. ':'';
  if(!armed()&&count===0)intro='';
  const recap=recheck(lead);
  // Only consolidate consecutive, identical rejected ballots at the end of chat.
  // Other candidates, changed evidence, questions, fills and session alerts stay separate.
  const signature=recap&&rows.every(rejectedReview)?JSON.stringify(rows.map(r=>[
    r.mint,r.symbol,r.votes,r.vetoes,r.action,r.amount,r.mint_check,r.quote_check,
    r.roster,...inputsFor(r).map(({key})=>[r[key+'_coverage'],r[key+'_status']])])):'';
  const replaceLast=signature&&lastReview?.signature===signature&&lastReview.run===statusData.run_id&&
    lastReview.cycle===statusData.cycle-1&&lastReview.at<at?lastReview.node:null;
  const card=recap?'<button class="link" data-scan="'+remember(lead)+'">View all 12 votes '+icon('right',13)+'</button>'+
    (rows.length>1?'<small>'+rows.length+' reviewed · '+count+' vetoed in this scan</small>':''):decisionCard(lead);
  const node=message(recap||((first?'':intro+' ')+compactReason(lead)),at,card,false,replaceLast);
  lastReview={run:statusData.run_id,cycle:statusData.cycle,at,node,signature,rows};
  if(first)scrollEnd();
}
// Explain only the selected saved ballot. Never infer a feed outage or a
// future vote from an absent sample. All text coming from a row is escaped.
function quorumBlocker(row){
  const vote=name=>row.votes.find(v=>v.agent===name);
  const reason=name=>typeof vote(name)?.reason==='string'?vote(name).reason.trim():'';
  const lines=[];
  for(const name of row.vetoes){
    const raw=reason(name);
    const detail=(raw==='Quote deferred · required Sniper chart check failed'?'Pip skipped pricing because the required chart check failed':
      /^Quote deferred · (?:Smart Money, Dev Check and Volume Flow|at least three independent checks) cannot pass$/.test(raw)?'Pip skipped pricing because three other checks could not pass':
      /^Quote deferred · /.test(raw)?'Pip deferred pricing':
      /^Quote skipped · no verified recent independent sale/.test(raw)?'No recent independent sale was verified':
      blockerText(raw.split(' · ')[0])).replace(/[.]+$/,'');
    const brief=detail.length>116?detail.slice(0,113).trimEnd()+'…':detail;
    lines.push('<b>'+esc(labels[name])+' veto</b> · '+esc(brief)+'.');
    if(name==='MACRO_CHIEF' && /^(?:entry |exit |Impact |Entry and immediate exit)/i.test(raw)){
      const blocked=['MACRO_CHIEF','SNIPER_EXEC','EXIT_MANAGER','LIQUIDITY_WARDEN']
        .filter(role=>vote(role).vote==='NO'&&reason(role)===raw).length;
      if(blocked>1)lines.push('That route check blocked '+blocked+' votes.');
    }
  }
  if(!row.vetoes.length&&!row.approved){
    const no=row.votes.filter(v=>v.vote==='NO').map(v=>roleLabel(v.agent,row));
    lines.push('Both risk checks passed. '+no.map(esc).join(', ')+' voted NO.');
  }
  if(row.approved)lines.push('This vote passed. Check wallet history for a confirmed trade.');
  if(row.vetoes.length&&vote('WHALE_TRACKER').vote==='NO'&&
      /Large\/tracked buyers 0 \(/.test(reason('WHALE_TRACKER')))
    lines.push('Smart Money found no qualifying large buyers.');
  return lines.join(' ');
}
function evidenceGap(row){
  const notes=[];
  if(/^search skipped · no verified two-way quote$/i.test(row.x_status))
    notes.push('Pip skipped X because it could not verify both a buy and a sale.');
  else if((row.yes<9||row.vetoes.length)&&/^Search saved · no qualifying gap to 10$/.test(row.x_status))
    notes.push('An X vote alone could not qualify this token, so Pip saved the search.');
  if(/warming up/i.test(row.tg_status))notes.push('Telegram was still warming up.');
  else if(/^No direct opt-ins/.test(row.tg_status))notes.push('Telegram had no recent opt-ins for this token.');
  if(/Pump fee-sharing address/.test(row.dev_status))notes.push('Pump lists a fee-sharing account. Dev Check needs the original launch signer.');
  else if(/creator address is off-curve/.test(row.dev_status))notes.push('The listed account cannot sign the launch transaction itself.');
  else if(/review limit reached at \d+ (?:signatures|successful transactions)/.test(row.dev_status))notes.push('Dev Check hit its history limit.');
  else if(/history paging in progress/.test(row.dev_status))notes.push('Dev Check was reading older transaction pages.');
  else if(/history paging paused/.test(row.dev_status))notes.push('Dev Check paused at the public request limit.');
  else if(/extended public creator review paused/.test(row.dev_status))
    notes.push('The longer creator check was paused on this scan.');
  else if(/creator transactions verified|check pending|provider cooling down/.test(row.dev_status))
    notes.push('Creator history was still being checked.');
  return notes.join(' ');
}
// Saved, wallet-sized reviews only. The same review can be in both feeds.
function quorumHistory(rows,active){
  const unique=new Map();
  for(const r of rows){
    if(r?.source!=='live'||!sameStrategy(r)||!r.mint||!num(r.at)||r.vote_path?.watches_only!==false||
       r.faults?.length||!currentRoleBallot(r)||(usesStrength(r)?!validStrengthPath(r):r.approved!==(r.yes>=10&&!r.vetoes.length))||
       !r.votes.some(v=>v.agent==='POSITION_SIZER'&&v.vote==='YES'))continue;
    unique.set(r.at+'-'+key(r),r);
  }
  const sample=[...unique.values()].sort((a,b)=>b.at-a.at).slice(0,80);
  const intro=active?usesStrength()?strengthRule:'A swap needs 10 YES votes, both risk approvals and final wallet checks.':voteLimit;
  if(!sample.length)return {reply:intro+' No recent wallet-sized reviews to compare.'};
  const best=sample.reduce((a,b)=>a.yes>=b.yes?a:b);
  const approved=sample.filter(r=>r.approved===true&&r.yes>=10&&!r.vetoes.length).length;
  let reply=intro+'<br>Best of '+sample.length+' recent wallet-sized '+(sample.length===1?'review':'reviews')+
    ' · <b>'+tokenName(best)+' at '+best.yes+'/12</b>. '+approved+' passed the vote.'+
    '<br>'+quorumBlocker(best);
  if(usesStrength(best))return {reply,best};
  const missing=[['x','X'],['tg','Telegram'],['dev','Dev Check']].filter(([k])=>
    sample.every(r=>r[k+'_coverage']===false)).map(([,label])=>label);
  if(missing.length===3&&sample.every(r=>r.votes.every(v=>!['X_SENTIMENT','TG_SCANNER','DEV_WATCHER'].includes(v.agent)||v.vote==='NO'))){
    const extra=evidenceGap(best);
    if(extra)reply+='<br>'+extra;
    reply+='<br>X, Telegram and Dev Check voted NO throughout this sample. The 9/12 ceiling applies only to these reviews.';
    if(best.yes+3<10)reply+=' Even three more YES votes would bring '+tokenName(best)+' to just '+(best.yes+3)+'/12.';
    else if(best.vetoes.length)reply+=' More votes cannot override the veto.';
    else reply+=' This token needed '+(10-best.yes)+' more YES '+(best.yes===9?'vote':'votes')+'.';
  }else if(missing.includes('X')&&missing.includes('Telegram')){
    reply+=' When X and Telegram both vote NO, all ten other agents must agree.';
  }
  return {reply,best};
}
// An explicit review question can mention "buy" without requesting a trade.
// Match entire symbols and case-sensitive mint addresses, never prefixes.
function matchingPass(s){
  if(!s||s.approved!==true||s.entered!==false||!num(s.at)||s.source!=='live')return null;
  const match=savedPasses.filter(r=>r.mint===s.mint&&r.at===s.at&&r.cycle===s.cycle&&r.roster===s.roster);
  return match.length===1?match[0]:null;
}
function archivedCheck(s){
  const note=matchingPass(s)?.entry_block;
  if(!note||!num(note.at)||note.at<s.at||note.at>s.at+120||typeof note.title!=='string'||typeof note.detail!=='string')return null;
  return note;
}
// Use the exact ticket and conversion from this review, never the open wallet or a later quote.
function quotePreview(s,compact=false){
  const c=s?.cost_preview;
  if(!c||s.archived||s.source!=='live'||(Object.hasOwn(s,'reference_only')&&s.reference_only!==false)||s.quote_coverage!==true||
     s.vote_path?.watches_only!==false||s.faults?.length||c.rent_included!==false||
     ![s.amount,c.loss_pct,c.recovery_pct,c.fees_usd,c.net_usd,c.usdc_price].every(num)||
     s.amount<=0||c.fees_usd<0||c.recovery_pct<0||c.usdc_price<.995||c.usdc_price>1.005||
     c.net_usd+c.fees_usd<=0||(c.loss_pct>0)!==(c.recovery_pct>0))return '';
  const dollars=n=>n.toLocaleString('en-US',{style:'currency',currency:'USD',minimumFractionDigits:6,maximumFractionDigits:6});
  const magnitude=n=>Math.abs(n)<.001?'under 0.001%':Math.abs(n).toFixed(3)+'%';
  const gap=c.loss_pct===0?'Break-even':magnitude(c.loss_pct)+(c.loss_pct>0?' short':' above cost');
  if(compact)return '<div class="quoteLine">Estimated resale at review · <b>'+esc(dollars(c.net_usd))+
    '</b> after fees · '+esc(gap)+' · Rent excluded</div>';
  const recovery=c.recovery_pct>0?'To break even, the minimum resale quote before fees would need to rise by '+
    magnitude(c.recovery_pct)+' with fees unchanged.':'The quoted minimum covered the ticket and estimated network fees.';
  return '<section class="costReplay"><div class="bar"><strong>Wallet-sized quote at review</strong>'+
    '<span class="pill '+(c.loss_pct>0?'amber':'gray')+'">'+esc(gap)+'</span></div>'+
    grid([['Entry size',usdc(s.amount)+' USDC'],['USD per USDC',dollars(c.usdc_price)],
      ['Network fees, both ways',dollars(c.fees_usd)],['Estimated resale after fees',dollars(c.net_usd)]])+
    '<p>'+esc(recovery)+' This estimate excludes token account rent. Actual proceeds can differ.</p></section>';
}
function recordedCosts(s){
  const c=matchingPass(s)?.cost_replay;
  if(!c||![c.debit_usd,c.fees_usd,c.net_usd,c.gap_pct,c.rate].every(num)||typeof c.exceeds!=='boolean')return null;
  const above=c.exceeds&&c.gap_pct.toFixed(3)==='5.000';
  const pct=above?'>5.000%':c.gap_pct.toFixed(3)+'%';
  const dollars=n=>'$'+n.toFixed(6);
  const caption=c.exceeds?'Above the 5% cap':'Within the 5% cap';
  const sentence='Rechecking the saved quote gives a '+pct+' gap before account deposits. '+caption+'.';
  const detail='<section class="costReplay"><div class="bar"><strong>Saved quote recheck</strong>'+
    '<span class="pill '+(c.exceeds?'red':'gray')+'">'+esc(pct)+'</span></div>'+
    '<p>'+caption+' for buying and immediately selling. Both network fees are deducted. Account deposits are excluded. This estimate cannot establish why a trade stopped.</p>'+
    grid([['Entry value',dollars(c.debit_usd)],['Network fees, both ways',dollars(c.fees_usd)],['Minimum resale after fees',dollars(c.net_usd)],['Saved USDC rate','$'+String(c.rate)]])+'</section>';
  return {sentence,detail};
}
function historicalNotice(s){
  const n=archivedCheck(s);
  return (n?'<div class="noticeMatch"><small>Wallet check · '+esc(when(n.at,true))+'</small><strong>'+esc(n.title)+'</strong><p>'+esc(n.detail)+' No order was sent on that check.</p></div>':'')+
    (recordedCosts(s)?.detail||'');
}
function savedPricePath(s,history){
  const rows=history?.rows;
  if(!Array.isArray(rows))return '';
  const matches=rows.filter(r=>r&&r.mint===s.mint&&r.at===s.at&&r.roster===s.roster&&r.cycle===s.cycle);
  if(matches.length!==1)return '';
  const {marks,sample}=matches[0], times=[300,900,3600];
  if(!Array.isArray(marks)||marks.length!==times.length)return '';
  const items=[];
  for(const [i,m] of marks.entries()){
    if(!m||m.seconds!==times[i])return '';
    let value;
    if(m.state==='observed'&&num(m.change_pct)&&m.change_pct>=-100&&
        num(m.elapsed)&&m.elapsed>=m.seconds&&m.elapsed<m.seconds+60)value=pct(m.change_pct);
    else if(m.state==='pending')value='Waiting';
    else if(m.state==='missing'||m.state==='conflict')value='No reading';
    else return '';
    items.push([m.seconds/60+' min',value]);
  }
  let range='';
  if(sample&&Number.isInteger(sample.count)&&sample.count>0&&num(sample.low)&&num(sample.high)
      &&sample.low>=-100&&sample.low<=sample.high){
    range='First 15 min · '+sample.count+(sample.count===1?' sample at '+pct(sample.low):
      ' samples from '+pct(sample.low)+' to '+pct(sample.high))+'. ';
  }
  return '<strong>Price after the vote</strong>'+grid(items)+'<p>'+esc(range)+
    'Each checkpoint uses the first same-pool price recorded in the next minute. Prices exclude costs and do not show wallet returns.</p>';
}
async function loadSavedPricePath(s,node){
  if(!node)return;
  let detail='';
  try{detail=savedPricePath(s,await getJSON('approval-prices'))}catch{}
  // The user may have closed the sheet or selected a different approval.
  if(node===$('savedPricePath'))node.innerHTML=detail||'<p>Later prices unavailable for this review.</p>';
}
function reviewLookup(input,records){
  const explain=/\b(?:why|what happened|did (?:we|you|pip)|was|review|votes?|rejected|skipped|vetoed|blocked)\b/i.test(input);
  const command=/^(?:(?:please|pip|can you|could you)\s+)*(?:buy|sell|place|transfer|send|trade|execute|swap|deposit|withdraw)\b/i.test(input);
  if(command)return {};
  const mint=input.match(/\b[1-9A-HJ-NP-Za-km-z]{32,44}\b/)?.[0];
  const asked=input.match(/(?:^|\s)\$([A-Za-z0-9_.-]{1,32})/);
  let symbol=asked?.[1]?.replace(/\.+$/,'');
  if(!symbol&&explain&&!mint){
    const match=input.match(/\b(?:buy|bought|sell|skip(?:ped)?|reject(?:ed)?|review|veto(?:ed)?|trade|votes? (?:for|on)|happened to)\s+(?:the token\s+)?([a-z0-9_-]{1,32})(?=\s|[.,?!]|$)/i);
    if(match&&!/^(?:it|this|that|any|anything|the|a|no|one|some|more|tokens?|coins?|votes?|today|yet|again|now)$/i.test(match[1]))symbol=match[1];
    if(!symbol){
      const words=new Set(input.toUpperCase().match(/[A-Z0-9_-]+/g)||[]);
      symbol=records.map(r=>String(r.symbol||'').replace(/^\$/,'')).find(t=>t.length>=3&&
        !/^(?:YES|NO|THE|WHY|YOU|PIP|VOTES?|FOR|CAN|HOW|WAS|WHAT|NOT|BUY|DID|HIT|TEN|GET|TRADE|WALLET)$/i.test(t)&&words.has(t.toUpperCase()));
    }
  }
  if(!symbol&&!mint)return {};
  const matches=records.filter(r=>r?.source==='live'&&r.mint&&
    (mint?r.mint===mint:String(r.symbol||'').replace(/^\$/,'').toLowerCase()===symbol.toLowerCase()));
  if(!matches.length)
    return {error:'I couldn’t find that token in the current scan, latest 80 decisions or saved approvals. Its result is unknown.'};
  const score=input.match(/\b(1[0-2]|[0-9])\s*(?:\/|(?:out\s+)?of)\s*12\b/i);
  const specific=/\b(?:approved|passed|cleared)\b/i.test(input);
  // Narrow the saved reviews first. A ticker alone can describe several mints.
  const candidates=matches.filter(r=>(!score||r.yes===Number(score[1]))&&(!specific||r.approved))
    .sort((a,b)=>b.at-a.at);
  if(!candidates.length)return {error:'I found the token but no saved review matching those conditions.'};
  const unique=new Map();
  for(const r of candidates)if(!unique.has(r.mint))unique.set(r.mint,r);
  if(unique.size>1)return {
    error:'More than one mint matches. Choose a token below to see its saved vote, or paste the exact public token mint.',
    choices:[...unique.values()].slice(0,4)
  };
  return {row:candidates[0],explain,multiple:new Set(matches.map(r=>r.mint)).size>1};
}

function shortMint(r){
  const value=String(r.mint);
  return esc(value.length>15?value.slice(0,6)+'…'+value.slice(-6):value);
}

function reviewChoices(rows){
  return (rows||[]).map(r=>'<button class="verdict" data-scan="'+remember(r)+'">'+
    '<div class="bar">'+token(r)+'<strong>'+esc(r.yes)+'/12</strong></div>'+
    '<p>'+shortMint(r)+' · '+esc(day(r.at))+' · '+esc(when(r.at,true))+'</p>'+
    '<span class="link">View votes '+icon('right',13)+'</span></button>').join('');
}

function ask(q){
  const input=q.trim().slice(0,200);if(!input)return;
  const t=Date.now()/1000,p=book(),s=scans(),n=totals();
  if(/^ARM\s+/i.test(input)){
    $('prompt').value='';
    message('This chat cannot authorize swaps. Keep the complete confirmation line in the private terminal.',t);
    return;
  }
  message(esc(input),t,'',true);$('prompt').value='';
  const text=input.toLowerCase();
  const found=reviewLookup(input,[...s,...historyRows,...savedPasses]);
  const selectedToken=found.row;
  const lead=selectedToken||s.slice().sort((a,b)=>b.yes-a.yes)[0];
  let reply,card='';
  if(!connected())reply='I can’t verify the supervisor heartbeat. Open System status to check the last update.';
  else if(found.error){reply=found.error;card=reviewChoices(found.choices)}
  else if(selectedToken&&found.explain){
    const r=selectedToken, live=currentScan()&&s.includes(r)&&r.cycle===statusData.cycle;
    reply=live?(recheck(r)||compactReason(r)):'Saved decision · '+esc(day(r.at))+' '+esc(when(r.at,true))+'<br>'+compactReason(r);
    if(found.multiple)reply='Shared symbol · Matching mint '+shortMint(r)+'<br>'+reply;
    card=decisionCard(r);
  }
  else if(/(armed|authoriz|signing|swaps? (on|off)|trading (on|off)|are (you|we) trading)/.test(text))
    reply='<b>'+esc(walletMode())+'</b> · '+esc(entryStatus())+'. '+esc(walletBlocker())+' Confirmed fills appear in History.';
  else if(!selectedToken&&/\b(?:reach|hit|get|possible|pass)\b.{0,24}\b(?:10|ten)\b|\b(?:10|ten)\s*(?:\/|of|out of)\s*(?:12|twelve)\b|\b(?:best|highest|top)\s+(?:score|vote|tally)|\bbottlenecks?\b|\bholding .{0,20}\bback\b|\bwhy .{0,24}(?:no trades?|not trading|n['’]?t .{0,12}trading|n['’]?t trading)\b/.test(text)){
    const result=quorumHistory([...historyRows,...s],armed());
    reply=result.reply;
    if(result.best)card=decisionCard(result.best);
  }
  else if(/strategy|roster/.test(text))
    reply='<b>'+strategyLabel()+'</b>. '+(usesStrength()?strengthRule:'Entry requires 10 YES votes, including Rug Filter and Risk Gate.');
  else if(/(gmgn|jupiter|coverage|evidence|social|developer|creator|data source|telegram|migration|volume|price strength|pool stability|holder stability|\bx\b)/.test(text)){
    const feeds=statusData.sources||{},report=sourceSummary();
    const item=report.items.find(({src})=>text.includes(src.label.toLowerCase())&&(src.key!=='x'||/\bx\b/.test(text)));
    reply=item?'<b>'+item.src.label+'</b> · '+item.state+'. '+esc(item.src.tip):
      /(gmgn|jupiter)/.test(text)?'Jupiter · '+esc(feeds.Jupiter||'No report')+'. GMGN · '+esc(feeds.GMGN||'No report')+'.':
      report.items.map(({src,state})=>src.label+' · '+state).join('<br>');
    if(item?.src.key==='tg'&&textValue(feeds['Telegram direct']))reply+=' Direct opt-ins need no group invite. Pip uses a verified enrolled group when available and never combines the two sources.';
    else if(item?.src.key==='tg'&&item.states.includes('Needs invite'))reply+=' A group moderator must add the bot as an ordinary member. Keep privacy mode on and grant no admin rights.';
    reply+=' Select a source in Checks for the token reviews.';
  }
  else if(/\b(?:7|seven)\s*(?:\/|of|out of)\s*(?:9|nine)\b|market (?:votes?|check|threshold)/.test(text)){
    reply=usesStrength()?strengthScreen:'Seven of nine market votes is the minimum that could reach ten if all three wallet checks passed. Both risk agents must still agree. This is a diagnostic only.';
    if(lead)card=decisionCard(lead);
  }
  else if(/\b(?:9|nine)\s*(?:(?:\/|of|out of)\s*(?:12|twelve)|yes|votes?)\b|\bwhy\b.*\b(?:9|nine)\b/.test(text)){
    if(!armed())reply=voteLimit;
    else if(lead){reply=compactReason(lead);card=decisionCard(lead)}
    else reply='Nine yes votes fall short. I need at least ten, including Rug Filter and Risk Gate.';
  }
  else if(/(withdraw|cash out|send.*binance|transfer.*binance)/.test(text))reply='Pip has no withdrawal control. Stop the signer, verify pending transactions and use your own compatible wallet. Check that the exchange currently accepts the exact asset on Solana. Open Wallet status for the checklist.';
  else if(/(usdc|usdt|wallet|connect|funding)/.test(text))reply=esc(walletBlocker())+' '+assetRule+' The 0.01 SOL starting reserve counts toward the '+ceiling+' limit. Use the wallet link for details. I’ll never ask for secrets here.';
  else if(/(sell|buy|send|purchase|execute|place an order|deposit|withdraw)/.test(text))reply='This chat can explain this session. It can’t place orders, transfer money, or change the rules.';
  else if(/(benchmark|40,?000|40k|day[ -]?trader|rgk)/.test(text))reply='<a href="/benchmark" target="_blank" rel="noopener noreferrer">40,000× benchmark</a> · The reported return is unverified. The comparison shows the growth required and the Day Trader exit levels. It cannot change an order.';
  else if(/(budget|limit|risk|stop|size|loss|veto rule|safe|fees|rent|pause|drawdown)/.test(text))reply=!riskLimits()?unverifiedRisk:
    profileName()+'. The '+ceiling+' total includes SOL and fees. '+(awaitingProfile()?'A new net balance profile sizes purchases from 5% to 10% of the original balance. ':'Each entry is <b>'+ticket()+'</b> including costs. ')+'The cap is 10% of current equity, with up to three positions. '+(num(capAtMark())?'Cap at the last mark '+usd(capAtMark())+'. ':'')+costWarning+' A 15% drop from entry cost triggers a stop when exits are active. '+breakerPolicy()+' Fills can be worse after price gaps.';
  else if(/(health|running|guardian|supervisor|status|online|errors)/.test(text)){
    const list=workerStatus();
    reply=list.filter(o=>o.valid).length+'/12 processes have a current heartbeat. '+list.filter(o=>o.voted).length+'/12 current processes have voted. '+(guardianLinked()?'Guardian is monitoring the supervisor.':'Guardian is unverified.')+' '+esc(n.scans||0)+' reviews, '+esc(n.vetoes||0)+' vetoes and '+esc(n.errors||0)+' errors so far.';
  }
  else if(selectedToken||/(vote|agent|why|skip|veto|scan|token|coin|last|reject|repeat|recheck)/.test(text)){
    const r=selectedToken||(/skip|reject/.test(text)?s.filter(row=>!row.approved).sort((a,b)=>b.yes-a.yes)[0]:lead);
    if(r){
      const current=currentScan()&&s.includes(r)&&r.cycle===statusData.cycle;
      reply=current?(recheck(r)||compactReason(r)):'Saved decision · '+esc(day(r.at))+' '+esc(when(r.at))+'<br>'+compactReason(r);
      card=decisionCard(r);
    }
    else if(s.length&&/skip|reject/.test(text))reply='No candidate failed the most recent vote. A passed vote still requires wallet checks before a trade.';
    else reply='No recent live decision is available. Waiting for the next scan.';
  } else if(/(balance|profit|return|doing|performance|pnl|equity|position|trade|cash|p&l)/.test(text))reply=summary();
  else if(/(sol|btc|bitcoin|market)/.test(text)){
    const sym=text.includes('btc')||text.includes('bitcoin')?'BTC':'SOL';
    const row=market.charts?.[sym]?.at(-1);
    reply=row?sym+' was <b>'+marketPrice(sym,row[4])+'</b> at the last market update, '+esc(when(market.at,true))+'.':'There’s no fresh market sample for '+sym+'.';
  }else reply='I can look up this session’s performance, risk limits, votes, and scan results. Try “Why did you skip?” or include a $symbol from History.';
  message(reply,t,card);scrollEnd();
}
function showHistory(){
  const fills=currentLog==='fills', f=$('filter').value, query=$('search').value.toLowerCase().trim();
  $('filter').hidden=fills;
  const passLog=!fills&&f==='approval';
  const term=$('search').value.trim();
  const exactMint=/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(term);
  const searchSaved=!fills&&f==='all'&&Boolean(term);
  let source=passLog?savedPasses:historyRows;
  if(searchSaved){
    const missing=savedPasses.filter(a=>!source.some(b=>a.mint===b.mint&&a.at===b.at&&a.roster===b.roster&&a.cycle===b.cycle));
    source=source.concat(missing).sort((a,b)=>b.at-a.at);
  }
  const list=(fills?[...(book().history||[])].reverse():source).filter(s=>{
    if(exactMint?s.mint!==term:!String(s.symbol+' '+s.mint).toLowerCase().includes(query.replace(/^\$/,'')))return false;
    if(fills||f==='all')return true;
    return f==='veto'?s.vetoes.length:f==='approval'?s.approved:f==='market'?s.market_screen?.met===true:!s.approved&&!s.vetoes.length;
  });
  $('histCaption').textContent=fills?'Finalized Solana transactions':passLog?
    savedPasses.length+' saved vote passes'+(Number.isSafeInteger(totals().approved)?' · '+totals().approved+' all-time':'')+
    ' · Up to 32 from retained logs. See Confirmed fills for purchases.':f==='market'?'At least 7 of 9 market votes, including required checks for each strategy.':searchSaved?'Searching the latest 80 decisions and saved approvals':'Most recent 80 live-feed decisions';
  const headers=['Time','Token',fills?'Value':'Price',fills?'P&L':'Votes',fills?'Action':'Result'];
  const head='<div class="historyRow head">'+headers.map(h=>'<span>'+h+'</span>').join('')+'</div>';
  $('ledger').innerHTML=!list.length?'<div class="empty">'+(fills?'No matching confirmed transactions.':'No matching decisions.')+'</div>':head+list.map(s=>{
    const start=fills?'<div class="historyRow">':'<button class="historyRow" data-scan="'+remember(s)+'">';
    const team=fills?'':legacy(s)?'Earlier':usesStrength(s)?'Strength':'Original';
    return start+'<span>'+esc(when(s.at,true))+'<small>'+esc(day(s.at))+'</small></span>'+token(s)+'<span>'+price(fills?s.amount:s.price)+'</span>'+(fills?'<span class="'+tint(s.pnl)+'">'+signedPnl(s.pnl)+'</span><span>'+esc(s.action.replaceAll('_',' '))+'</span></div>':'<span>'+esc(s.yes)+'/12<small>'+team+'</small></span>'+pill(s)+icon('right')+'</button>');
  }).join('');
}
function resetHistory(){
  $('filter').value='all';$('search').value='';selectLog('scans');
}
function selectLog(log){
  currentLog=log;
  document.querySelectorAll('[data-log]').forEach(el=>{
    const selected=el.dataset.log===log;
    el.classList.toggle('on',selected);
    el.setAttribute('aria-pressed',String(selected));
  });
}
const viewAnchors={overview:'#overview',workers:'#agents',checks:'#checks',history:'#history'};
function viewFromAnchor(){
  const name=Object.keys(viewAnchors).find(k=>viewAnchors[k]===window.location?.hash);
  if(name&&name!==currentView)switchView(name);
}
function switchView(v){
  if(!Object.hasOwn(viewAnchors,v))return;
  if(window.history?.replaceState&&window.location?.hash!==viewAnchors[v]){
    try{window.history.replaceState(null,'',viewAnchors[v])}catch{}
  }
  if($('sheet').open)$('sheet').close();
  if($('chatPanel')?.open)$('chatPanel').close();
  currentView=v;$('overview').hidden=v!=='overview';$('history').hidden=v!=='history';$('workers').hidden=v!=='workers';$('checks').hidden=v!=='checks';
  document.querySelectorAll('nav button').forEach(b=>{b.classList.toggle('on',b.dataset.view===v);b.setAttribute('aria-pressed',String(b.dataset.view===v))});
  if(v==='history')showHistory();else if(v==='workers')drawWorkers();else if(v==='checks')drawChecks();else{drawChart();scrollEnd();updateHealth()}
  window.scrollTo(0,0);
}
function coinIcon(sym){
  if(sym==='BTC')return '<span class="coin btc">₿</span>';
  if(sym==='equity')return '<span class="coin">'+icon('chart')+'</span>';
  return '<span class="coin"><svg width="16" height="16" viewBox="0 0 28 24"><defs><linearGradient id="sol" x1="0" y1="1" x2=".8" y2="0"><stop stop-color="#a45bff"/><stop offset="1" stop-color="#44ffd1"/></linearGradient></defs><path fill="url(#sol)" d="M5 1h23l-5 5H0zM0 9h23l5 5H5zM5 17h23l-5 5H0z"/></svg></span>';
}
function drawChart(){
  const s=currentMarket,eq=s==='equity', chart=$('chart');
  const raw=eq?(book().wallet?book().equity_curve||[]:[]).map(p=>[p.at,p.equity,p.trading_pnl,p.external_debits_usd]):(market.charts?.[s]||[]).map(r=>[r[0],r[4]]);
  const cleaned=raw.filter(r=>num(r[0])&&r[0]>0&&num(r[1])).sort((a,b)=>a[0]-b[0]);
  const points=cleaned.filter(r=>r[0]>=cleaned.at(-1)[0]-hours*3600);
  chartSeries=points;
  $('chartTitle').innerHTML=coinIcon(s)+(eq?'Wallet equity':s==='SOL'?'Solana':'Bitcoin');
  const a=points[0]?.[1],b=points.at(-1)?.[1],change=eq||points.length<2||!(a>0)?null:100*(b/a-1);
  const trade=eq?points.at(-1)?.[2]:null;
  $('chartPrice').textContent=marketPrice(s,b);
  $('chartChange').textContent=eq?(num(trade)?pnlTitle()+' '+signedPnl(trade):''):pct(change);
  $('chartChange').className=tint(eq?trade:change);
  const origin=statusData.sources?.[s]||'';
  const minutes=points.length?Math.floor((points.at(-1)[0]-points[0][0])/60):0;
  const span=points.length&&minutes<hours*60-1?' · '+(minutes?minutes+' min':'<1 min')+' tracked':'';
  $('chartSource').textContent=eq?(hasDebit()?'External debits '+usd(book().external_debits_usd):holdingsOnly()?'SOL + USDC · No swaps recorded':'Equity in USD'+span):points.length?origin==='Binance USDC'?'Binance · 5 min · USDC':origin+' · 5 min · USD':'Market unavailable';
  plotChart(chart,points,eq,s,change);
}
// Space market samples by timestamp, including gaps in the observation series.
function plotChart(chart,points,eq,s,change){
  const w=Math.max(140,chart.clientWidth||320),h=Math.max(60,chart.clientHeight||112);
  const axis=$('chartAxis'), empty=!points.length;
  if(axis)axis.innerHTML='';
  chart.onpointermove=null;chart.onpointerleave=null;
  if(empty){
    chart.innerHTML='<div class="empty">'+(eq?'No verified wallet history yet':'Waiting for a fresh price series')+'</div>';
    chart.setAttribute?.('aria-label',eq?'No verified wallet history yet':'Market series unavailable');
    return;
  }
  const values=points.map(r=>r[1]),hi=Math.max(...values),lo=Math.min(...values);
  const begin=points[0][0],end=points.at(-1)[0],delta=end-begin;
  const span=hi-lo,origin=eq?'Wallet':s;
  const label=n=>n.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
  const labelWidth=Math.min(91,Math.max(43,label(hi).length*6.6+13));
  const margin=9,plotW=w-labelWidth-margin-4,plotH=h-2*margin;
  const fmt=n=>n.toFixed(2);
  const xy=points.map(([t,y])=>[4+plotW*(delta>0?(t-begin)/delta:1),margin+(span?plotH*(hi-y)/span:plotH/2)]);
  const color=eq?'#81b6ff':!num(change)||!change?'#94a3b8':change<0?'#ff6e84':'#44efba';
  const d='M'+xy.map(p=>p.map(fmt).join(',')).join(' L');
  const [x,y]=xy.at(-1);
  const rows=span&&hi.toFixed(2)!==lo.toFixed(2)?[0,.5,1]:[.5];
  const yLines=rows.map(f=>{
    const yy=margin+plotH*f;
    return '<path stroke="#29313c" stroke-dasharray="3 5" d="M4 '+fmt(yy)+'H'+fmt(x+5)+'"/>'+
      '<text fill="#939eae" font-size="10.5" font-family="ui-monospace,Consolas,monospace" text-anchor="end" x="'+(w-1)+'" y="'+fmt(yy+3.7)+'">'+esc(label(hi-span*f))+'</text>';
  }).join('');
  if(axis){
    const n=delta>0?w<410?4:6:1;
    axis.style&&(axis.style.paddingRight=labelWidth+'px');
    const format=new Intl.DateTimeFormat([],{hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
    axis.innerHTML=Array.from({length:n},(_,i)=>'<span>'+esc(format.format((begin+delta*i/Math.max(n-1,1))*1000))+'</span>').join('');
  }
  chart.setAttribute?.('aria-label',origin+' · '+hours+' hour chart. Low '+marketPrice(s,lo)+', high '+marketPrice(s,hi)+', latest '+marketPrice(s,values.at(-1)));
  chart.innerHTML='<svg viewBox="0 0 '+w+' '+h+'" aria-hidden="true"><defs><linearGradient id="area" x1="0" x2="0" y1="0" y2="1"><stop stop-color="'+color+'" stop-opacity=".27"/><stop offset="1" stop-color="'+color+'" stop-opacity=".008"/></linearGradient></defs>'+
    yLines+'<path fill="url(#area)" d="'+d+' L'+fmt(x)+','+h+' L4,'+h+'Z"/>'+
    '<path stroke="'+color+'" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.85" fill="none" d="'+d+'"/>'+
    '<circle cx="'+x+'" cy="'+y+'" r="7" fill="'+color+'" opacity=".16"/><circle cx="'+x+'" cy="'+y+'" r="3.6" fill="'+color+'"/>'+
    '<g id="guide" display="none"><path stroke="#8495ac" stroke-dasharray="3 3" d="M0 0V'+h+'"/><circle id="dot" cy="0" r="4" fill="'+color+'" stroke="#091016" stroke-width="1.5"/></g></svg><div class="tooltip" id="tip" hidden></div>';
  chart.onpointermove=e=>{
    const rel=e.clientX-chart.getBoundingClientRect().left;
    let lower=0,upper=xy.length-1;
    while(upper>lower){
      const mid=(lower+upper)>>1;
      if(xy[mid][0]<rel)lower=mid+1;else upper=mid;
    }
    const i=lower&&rel-xy[lower-1][0]<xy[lower][0]-rel?lower-1:lower;
    const g=$('guide');if(!g)return;
    g.removeAttribute('display');g.setAttribute('transform','translate('+xy[i][0]+',0)');
    $('dot').setAttribute('cy',xy[i][1]);const tip=$('tip');tip.hidden=false;
    const [at,mark,pnl]=points[i];
    tip.textContent=day(at)+' · '+when(at)+' · '+marketPrice(s,mark)+(eq&&num(pnl)?' · '+pnlTitle()+' '+signedPnl(pnl):'');
    tip.style.left=Math.max(0,Math.min(w-tip.offsetWidth,xy[i][0]-tip.offsetWidth/2))+'px';
    tip.style.top=xy[i][1]<44?Math.max(0,h-tip.offsetHeight-4)+'px':'2px';
  };
  chart.onpointerleave=()=>{if($('guide')){$('guide').setAttribute('display','none');$('tip').hidden=true}};
}

// The desk has a single selected ballot. Selecting a row only changes the view.
let picked='', boardKey='', ballotList=[], listMarkup='', faceMarkup='';
let savedPasses=[];
const agentIcon=(name,s)=>name==='RUG_GUARD'?'shield':usesStrength(s)?
  ({X_SENTIMENT:'chart',TG_SCANNER:'stability',DEV_WATCHER:'team'}[name]||name):name;
function showDeskValue(id,value){
  const node=$(id);
  if(node&&node.textContent!==value)node.textContent=value;
}
function updateDeskStatus(){
  if(!$('cycleClock')||!$('ballotBoard'))return;
  const p=book(), n=totals(), ready=connected()&&currentScan(), scanning=statusData.phase==='scanning';
  const count=x=>Number.isSafeInteger(x)&&x>=0?x.toLocaleString('en-US'):'—';
  showDeskValue('fillCount',p.wallet&&Array.isArray(p.history)?count(p.history.length)+(p.history.length>=256?'+':''):'—');
  showDeskValue('sessionReviews',count(n.scans));
  showDeskValue('sessionPasses',count(n.approved));
  showDeskValue('sessionVetoes',count(n.vetoes));
  const pass=$('lastPass'), previous=savedPasses[0];
  if(pass){
    pass.hidden=!ready||!previous||ballotList.length>=3||!ballotList.length;
    if(!pass.hidden){
      pass.dataset.scan=remember(previous);
      showDeskValue('passToken','$'+String(previous.symbol).replace(/^\$/,'')+' · '+previous.yes+'/12');
      showDeskValue('passWhen',day(previous.at)+' · '+when(previous.at));
    }
  }
  const seconds=secondsUntilScan();
  showDeskValue('cycleClock',!ready?'Scanner unverified':scanning?'Scanning Solana…':
    seconds>0?'Next scan in '+seconds+'s':'Waiting for scan');
  $('scanLed').classList.toggle('warn',!ready);
  const note=statusData.execution_note, el=$('lastBlock');
  const visible=ready&&p.pending===false&&statusData.mode==='live'&&statusData.paper===false&&
     note&&num(note.at)&&note.at>0&&note.at<=Date.now()/1000&&Date.now()/1000-note.at<86400&&
     typeof note.title==='string'&&typeof note.detail==='string';
  if(el){
    el.hidden=!visible;
    showDeskValue('blockTime',visible?day(note.at)+' · '+when(note.at,true):'');
    showDeskValue('blockTitle',visible?note.title:'');
    showDeskValue('blockDetail',visible?note.detail:'');
  }
}
function selectRow(entry,selected){
  const s=entry.row;
  const str=price(s.price);
  return '<button class="pickRow" aria-pressed="'+selected+'" data-pick="'+remember(s)+'" aria-label="View the '+esc(s.symbol)+' ballot, '+s.yes+' YES votes">'+
    '<span class="pickToken">'+token(s)+'<small>'+esc(str)+'</small></span>'+
    '<span class="pickYes">'+s.yes+'<small>/12</small></span>'+pill(s)+icon('right',15)+'</button>';
}
function boardFace(entry,verified){
  const s=entry.row, tokenId=remember(s);
  const tiles=Object.keys(labels).map(name=>{
    const v=s.votes.find(x=>x.agent===name);
    const veto=s.vetoes.includes(name),yes=v.vote==='YES',caption=roleLabel(name,s);
    const value=veto?'Veto':yes?'Yes':'No';
    return '<button data-role="'+name+'" data-row="'+tokenId+'" class="voteTile '+(veto?'blocked':yes?'positive':'declined')+'" aria-label="'+esc(caption)+' · '+value+'. View reason">'+
       '<span class="tileLine">'+icon(agentIcon(name,s),18)+'<b>'+value+'</b></span><span>'+esc(caption)+'</span></button>';
  }).join('');
  const why=s.approved?'Vote passed. Check confirmed fills to see if the wallet bought it.':
    (entry.reasons[0]||'This candidate needs at least 10 YES votes and both risk approvals.')
      .replace(' veto · Risk · ',' veto · ').replace('Price impact above the cap','Price impact above 1%');
  return '<div class="candidate"><div class="candidateName">'+token(s)+pill(s)+'</div>'+
    '<small>'+esc(verified?'Reviewed':'Recorded')+' · '+esc(when(s.at,true))+'</small>'+
    '<div class="mainScore"><b>'+s.yes+'</b><span>/12</span> YES</div></div>'+
    '<div class="voteMatrix">'+tiles+'</div>'+
    '<button data-scan="'+tokenId+'" class="whyLine '+(s.vetoes.length?'stop':s.approved?'pass':'')+'">'+icon(s.vetoes.length?'shield':'info',15)+'<span>'+esc(why)+'</span>'+icon('right',14)+'</button>'+
    quotePreview(s,true);
}
function updateBoard(data){
  if(typeof window.pipBoardReviews!=='function'||!$('ballotBoard')?.setAttribute)return;
  const live=data.connected&&data.votersReady&&data.phase==='watching'&&fresh(data.at,30);
  let rows=[];
  try{rows=window.pipBoardReviews(data)}catch{rows=[]}
  const choice=rows.find(item=>key(item.row)===picked)||rows[0];
  picked=choice?key(choice.row):'';
  const version=JSON.stringify([data.run_id,data.cycle,data.phase,live,picked,data.connected,currentScan(),data.walletMode,
    data.feed_outages,rows.map(({row})=>[row.at,row.symbol,row.price,row.mint,row.votes,row.approved,
      row.amount,row.quote_coverage,row.reference_only,row.vote_path?.watches_only,row.cost_preview])]);
  if(boardKey===version)return;
  boardKey=version;ballotList=rows;
  const empty=!data.connected||!currentScan()?'Waiting for a fresh scanner update':
    data.phase==='scanning'?'Checking new candidates…':data.feed_outages?'Waiting for market data':
    data.scans?.length?'Waiting for a verified ballot':'No fresh candidates yet';
  const fallback='<div class="empty">'+empty+'</div>';
  const old=document.activeElement?.dataset;
  const holder=$('shortlist'), board=$('ballotBoard'), trigger=$('ballotOpen');
  const change=rows.map(item=>selectRow(item,item===choice)).join('')||fallback;
  if(listMarkup!==change){
    holder.innerHTML=change;
    listMarkup=change;
  }
  const face=choice?boardFace(choice,live):'<div class="waiting">'+icon('scanning',30)+'<strong>'+empty+'</strong><small>Each token needs a complete 12-agent review.</small></div>';
  if(faceMarkup!==face){board.innerHTML=face;faceMarkup=face}
  const cap=$('voteLimit');
  if(cap){
    cap.hidden=!(choice?.watch&&data.walletMode==='Watch only');
    cap.title='Size Calc, Sniper and Exit Manager require a verified wallet session.';
  }
  if(choice){
    trigger.dataset.scan=remember(choice.row);
    delete trigger.dataset.open;
  }else{
    trigger.dataset.open='voters';
    delete trigger.dataset.scan;
  }
  if(old?.pick&&rows.some(e=>key(e.row)===old.pick))
    holder.querySelector('[data-pick="'+old.pick+'"]')?.focus({preventScroll:true});
  if(old?.role&&old.row===picked&&Object.hasOwn(labels,old.role))
    board.querySelector('[data-role="'+old.role+'"]')?.focus({preventScroll:true});
}
function showRoleVote(name,id){
  const s=selected.get(id),v=s?.votes.find(x=>x.agent===name);
  if(!v||!Object.hasOwn(labels,name))return;
  const veto=s.vetoes.includes(name);
  const outcome=veto?'Veto':v.vote==='YES'?'Yes':'No';
  const required=vetoRoles.includes(name)||(usesStrength(s)&&strengthRequired.includes(name));
  const topic=inputsFor(s).find(src=>src.roles.includes(name));
  modal(roleLabel(name,s),'<div class="bar">'+token(s)+'<span class="pill '+(veto?'red':v.vote==='YES'?'green':'gray')+'">'+outcome+'</span></div>'+
    '<p class="voteReason">'+esc(blockerText(v.reason))+'</p>'+grid([['Review',day(s.at)+' · '+when(s.at,true)],['Confidence',v.confidence+'%'],['Role',vetoRoles.includes(name)?'Veto power':required?'Required':'One vote'],['Strategy',strategyName(s)]])+
    '<p>'+esc(topic?.rolling?topic.tip:purpose[name])+'</p><button class="sheetAction" data-scan="'+remember(s)+'">View all 12 votes '+icon('right')+'</button>');
}

function updateHealth(){
  const good=connected(),demo=statusData.feed_outages,workers=drawWorkers(),fallback=proxy('SOL')||proxy('BTC');
  const votersReady=workers===12&&(!guarded()||supervisor.online===12);
  const panel=$('decisionReview');
  const projection={...statusData,connected:good,walletMode:walletMode(),entryStatus:entryStatus(),
    riskVerified:Boolean(riskLimits()),armed:armed(),votersReady};
  if(panel&&typeof window.pipDecisionReview==='function'){
    try{
      window.pipDecisionReview(panel,projection);
    }catch{panel.hidden=true}
  }
  drawProfile();
  const evidence=sourceSummary(),empty=!inputRows().length;
  const offline=!good||demo||statusData.risk_outage||!votersReady||statusData.fault_streak||fallback||noExits()||book().stale?.length||evidence.gaps.length||invalidRisk()||belowFloor()||book().authorized&&!sessionFresh();
  const mode=walletMode();
  if($('mode').textContent!==mode)$('mode').textContent=mode;
  $('entryStatus').textContent=entryStatus();
  if($('strategyLabel'))$('strategyLabel').textContent=strategyLabel();
  $('mode').classList.toggle('auto',armed()||protective());
  const ageSecs=statusData.at?age(statusData.at):null;
  const stale=ageSecs!==null&&!currentScan();
  const halted=stoppedForLoss();
  $('healthText').textContent=!good?'Reconnecting':halted?protective()?'Stops only':'Halted':
    stale?'Scan delayed':workers!==12?workers+'/12 online':!votersReady?'Verify agents':invalidRisk()||belowFloor()?'Check wallet':
    noExits()?'Exits off':book().stale?.length?'Stale mark':book().authorized&&!sessionFresh()?'Verify wallet':
    fallback?'USD unavailable':demo?'Feed unavailable':statusData.risk_outage?'Risk data missing':
    statusData.fault_streak?'Vote faults':empty?statusData.phase==='scanning'?'Scanning…':'No candidates':
    evidence.gaps.length?'Data gaps':'Live feed';
  $('healthLight').classList.toggle('warn',Boolean(offline||stale||halted));
  const warning=!good?connectionWarning():stale?'Delayed scan. Values reflect the last update.':demo?'Market data unavailable. Waiting for a fresh feed.':statusData.risk_outage?'Required risk evidence is missing. Entries are blocked.':!votersReady?'Waiting for all 12 agents. New entries are blocked.':statusData.fault_streak?'A voting error blocked the affected review.':book().authorized&&book().stale?.length?'An open position has a stale quote. New entries are blocked.':'';
  const haltAlert=halted?(protective()?'Entries paused. Only hard and trailing stops are enabled.':stopsPolicy()?'Entries paused. Protective stops are unverified.':'All swaps paused, including exits.')+' Recheck after '+day(book().halt_until)+' at '+when(book().halt_until)+'.':'';
  // A saved signer message can outlive the local authorization. Use the current flags instead.
  const accountAlert=book().pending?'Pending transaction. No new orders can be submitted until it is resolved.':
    mode==='Verify wallet'||book().authorized&&!sessionFresh()?'Last reported swap authorization may still be active. Check the local terminal.':
    book().authorized&&halted?'The wallet session remains authorized.':
    book().authorized?'Automatic swaps authorized. '+(mode==='Auto · waiting'?walletBlocker():entryHold())+' Run Stop Swaps to revoke this session.':'';
  const marketAlert=fallback?'Binance USDC prices are for monitoring only. New entries require USD quotes for BTC and SOL.':'';
  const exitAlert=noExits()?'Automatic exits are off. Last known positions may still be open.':'';
  const verifyHalt=belowFloor()&&!halted;
  const riskAlert=priorBudget()?'Prior budget snapshot. Current wallet authorization is unverified. Check the signer locally.':
    invalidRisk()?unverifiedRisk:noPause()?(balanceFresh()?'':'Last known profile. ')+lossWarning:verifyHalt?walletBlocker():haltAlert;
  const notices=[warning,riskAlert,marketAlert,exitAlert,invalidRisk()||verifyHalt?'':accountAlert,historyAlert].filter(Boolean);
  $('notice').hidden=!notices.length;
  if($('notice').textContent!==notices.join(' '))$('notice').textContent=notices.join(' ');
  $('scanTime').textContent=statusData.at?'Last scan '+when(statusData.at,true)+(good&&currentScan()?'   ·   '+(statusData.phase==='scanning'?'Scanning…':secondsUntilScan()>0?'Next in '+secondsUntilScan()+'s':'Waiting for scan'):''):'Waiting for the first scan';
  if(book().wallet&&num(book().equity))$('capitalLabel').textContent=balanceFresh()?'Wallet equity':'Last known equity';
  $('cashLabel').textContent=book().wallet&&!balanceFresh()?'Last known USDC':'Available USDC';

  document.querySelector('.arenaHead .agents .led').classList.toggle('warn',!votersReady);
  document.querySelector('footer .led').classList.toggle('warn',Boolean(offline||stale||halted||statusData.fault_streak));
  drawChecks();
  if(currentView==='overview')updateBoard(projection);
  updateDeskStatus();
  syncSession();
}
function refreshAccount(){
  const p=book(),verified=Boolean(p.wallet)&&num(p.equity),net=tradingResult(p);
  $('capitalLabel').textContent=verified?(balanceFresh()?'Wallet equity':'Last known equity'):'Budget limit · SOL and fees included';
  $('balance').textContent=verified?usd(p.equity):ceiling;$('balance').classList.toggle('compact',usd(p.equity).length>10);
  drawProfile();
  $('pnl').innerHTML=verified?esc(pnlTitle(p))+' '+signedPnl(net)+(num(net)&&num(p.capital)&&p.capital>0?' <span class="pct">'+pct(100*net/p.capital)+'</span>':''):'<button data-open="wallet" class="setupbtn"><span class="led warn"></span> No balance reported '+icon('right',14)+'</button>';
  if(verified&&holdingsOnly(p)){
    $('pnl').innerHTML+='<span class="noFills">No swaps recorded · SOL and USDC value only</span>';
  }
  $('pnl').title=holdingsOnly(p)?markNote:'';
  if($('assetLine')){
    const detail=assetBreakdown(p);
    $('assetLine').textContent=detail;
    $('assetLine').hidden=!detail;
  }
  $('pnl').className='change '+(net<0?'neg':'');
  $('positions').textContent=p.wallet?(p.positions?.length||0)+' / 3':'—';$('cash').textContent=p.wallet?usdc(p.cash):'—';
  if(currentView==='history')showHistory();
  updateChat();
  if(currentView==='overview'||currentMarket==='equity')drawChart();
}
async function getJSON(path){
  const r=await fetch('/api/'+path,{cache:'no-store',signal:AbortSignal.timeout(4000)});
  if(!r.ok)throw Object.assign(Error('Connection lost'),{status:r.status});
  return r.json();
}
let statusError=0;
function connectionWarning(){
  const reason=statusError===403?'Dashboard access blocked. Reopen Pip from the local launcher.':
    statusError===404?'Status page unavailable. Reload Pip from the local launcher.':
    hasConnection?'Waiting for the local scanner to reconnect.':'Reconnecting to the local dashboard.';
  return reason+' Wallet status is unverified.'+(statusData.portfolio?' Showing the last available snapshot.':'');
}
let drawn='',historyAlert='',scope='',batchId='',revisionId=0;
const streams={
  market:{seen:0,busy:0,error:false},
  decisions:{seen:0,busy:0,error:false}
};
function updateAlert(){
  historyAlert=streams.market.error&&streams.decisions.error?'Chart and history unavailable. Retrying.':
    streams.market.error?'Chart unavailable. Retrying.':streams.decisions.error?'History unavailable. Retrying.':'';
}
// Optional feeds never hold the status poll. An answer from an older scan
// cannot replace the current chart or decisions, even after a reconnect.
async function secondary(name,id){
  const stream=streams[name];
  if(stream.seen===id||stream.busy===id)return;
  stream.busy=id;
  try{
    const result=await getJSON(name);
    if(id!==revisionId)return;
    if(name==='market'){
      if(!result||typeof result!=='object')throw Error('Market unavailable');
      market=result;
      if(currentView==='overview'&&currentMarket!=='equity')drawChart();
    }else{
      if(!Array.isArray(result?.rows))throw Error('History unavailable');
      historyRows=result.rows;
      savedPasses=Array.isArray(result.passed)?result.passed.filter(r=>r?.approved===true&&r.entered===false&&
        r.source==='live'&&r.vote_path?.watches_only===false&&currentRoleBallot(r)&&!r.vetoes.length&&r.yes>=10&&
        num(r.at)&&r.at>0&&r.at<=Date.now()/1000&&r.faults?.length===0).map(r=>({...r,archived:true})):[];
      if(currentView==='history'&&currentLog==='scans')showHistory();
    }
    stream.error=false;stream.seen=id;
  }catch{
    if(id!==revisionId)return;
    stream.error=true;
    if(name==='market'){
      market={};
      if(currentView==='overview'&&currentMarket!=='equity')drawChart();
    }else{
      historyRows=[];savedPasses=[];
      if(currentView==='history'&&currentLog==='scans')showHistory();
    }
  }finally{
    if(stream.busy===id)stream.busy=0;
    if(id===revisionId)updateAlert();
  }
}
async function refresh(){
  if(pending)return;pending=true;
  try{
    const data=await getJSON('status');
    if(!data?.status?.portfolio)throw Error('Incomplete status');
    supervisor=data.supervisor||{};statusData=data.status;guardian=data.guardian||{};
    hasConnection=true;statusError=0;
    const source=JSON.stringify([statusData.run_id,statusData.roster]);
    const id=JSON.stringify([source,statusData.cycle,statusData.at,statusData.execution_note?.at]);
    if(source!==scope){
      scope=source;market={};historyRows=[];savedPasses=[];picked='';boardKey='';
      lastReview=null;
      for(const stream of Object.values(streams))stream.error=false;
      updateAlert();
    }
    if(batchId!==id){batchId=id;revisionId++}
    const p=book(),tail=p.equity_curve?.at(-1);
    const revision=JSON.stringify([id,statusData.phase,connected(),p.history?.length,p.history?.at(-1),p.cash,
      p.connected,p.authorized,p.equity,p.trading_pnl,p.external_debits_usd,p.armed,p.message,p.positions,p.stale,
      p.halt_until,p.halt_policy,p.protective_stops_active,p.risk_mode,p.entry_cap,p.risk_unverified,
      p.lamports,p.pending,p.wallet,p.funded,p.capital,p.realized,p.unrealized,p.entry_strategy,
      statusData.limits,tail,ticket()]);
    if(drawn!==revision){
      refreshAccount();
      drawn=revision;
    }
    void secondary('market',revisionId);
    void secondary('decisions',revisionId);
  }catch(error){hasConnection=false;statusError=error?.status||0;drawn=''}
  finally{pending=false;updateHealth()}
}
document.addEventListener('click',e=>{
  const b=e.target.closest('button');if(!b)return;
  const {open,view,scan,market:asset,range,ask:question,log}=b.dataset;
  if(b.id==='askOpen'){
    $('chatPanel').showModal();scrollEnd();$('prompt').focus();
  }
  if(b.id==='chatClose')$('chatPanel').close();
  if(b.dataset.pick&&ballotList.some(item=>key(item.row)===b.dataset.pick)){
    picked=b.dataset.pick;updateHealth();
  }
  if(b.dataset.role)showRoleVote(b.dataset.role,b.dataset.row);
  if(b.dataset.fills){
    resetHistory();selectLog('fills');
    switchView('history');
  }
  if(b.dataset.worker)openWorker(b.dataset.worker);
  if(b.dataset.evidence)openSource(b.dataset.evidence);
  if(view){
    if(view==='history'&&!b.closest('nav')){resetHistory();if(b.dataset.filter)$('filter').value=b.dataset.filter}
    switchView(view);
  }
  if(open)openPanel(open);
  if(scan)voteDetails(selected.get(scan));
  if(asset){currentMarket=asset;document.querySelectorAll('[data-market]').forEach(x=>{x.classList.toggle('on',x===b);x.setAttribute('aria-pressed',String(x===b))});drawChart()}
  if(range){hours=Number(range);document.querySelectorAll('[data-range]').forEach(x=>{x.classList.toggle('on',x===b);x.setAttribute('aria-pressed',String(x===b))});drawChart()}
  if(log){if(currentLog!==log)$('search').value='';selectLog(log);showHistory()}
  if(question)ask(question);
});
$('question').addEventListener('submit',e=>{e.preventDefault();ask($('prompt').value)});
$('chatPanel').onclick=e=>{
  if(e.target!==$('chatPanel'))return;
  const r=e.target.getBoundingClientRect();
  if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.target.close();
};
$('close').onclick=()=>$('sheet').close();
$('sheet').onclick=e=>{const r=$('sheet').getBoundingClientRect();if(e.target===$('sheet')&&(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom))$('sheet').close()};
$('filter').onchange=showHistory;$('search').oninput=showHistory;
$('flow').onscroll=()=>{$('jump').hidden=bottom()};
$('jump').onclick=scrollEnd;
window.addEventListener('resize',()=>{if(currentView==='overview')drawChart()});
window.addEventListener('hashchange',viewFromAnchor);
viewFromAnchor();
document.addEventListener('visibilitychange',()=>{if(!document.hidden){updateHealth();refresh()}});
refresh();setInterval(()=>{if(!document.hidden)refresh()},2500);setInterval(()=>{if(!document.hidden)updateHealth()},1000);
