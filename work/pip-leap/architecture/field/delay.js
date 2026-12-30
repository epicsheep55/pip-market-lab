function delayed(){
 const z=data.timing,g=z.groups[options.list],s=g.rates[options.deduction],a=g.rows;
 const primary=options.list==='majors',cnt=a.filter(x=>x.state==='paired'&&x.kept).length;
 const pairs=a.filter(t=>t.state==='paired');
 const won=pairs.filter(t=>t.cases[options.deduction].leader>0).length;
 const result=s.n?'The leader averaged '+pct(s.leader)+' over the next holding period, '+pp(s.gap)+' against the same eligible coins held equally.':'There are no complete comparisons with at least two eligible coins.';
 headline('Did the strongest move last?',result+' The test waits 20 minutes after picking the leader and checks a sale 20 minutes later.');
 select('list','Watchlist',[['majors','BTC, ETH, SOL, BNB, XRP'],['related','JUP, ORCA, PYTH, RAY, RENDER']]);rate('deduction');
 caption('The leader is the strongest mover among coins that cleared both risk checks. We keep the original pick when votes change later.');
 metrics([
 ['Ranked and priced',s.n+' / '+z.n,z.received+' of '+z.n*4+' snapshots available'],
 ['Positive after cost',s.n?won+' / '+s.n:'—','Against idle cash'],
 ['10+ at both checks',num(cnt),'Both risk checks required'],
 ['All size tests clear',num(g.clearing.length),'Also needs votes at both times']
 ]);
 const cases=a.map(x=>{
  const q=x.cases[options.deduction];
  return {a:x.state==='paired'?q.leader:null,b:x.state==='paired'?q.equal:null,label:x.name||loc(x.stamp),stamp:x.stamp,why:({empty:'No pick',single:'One coin',missing:'Missing'})[x.state]}
 });
 plot(primary?'Large public markets':'Solana-related names','20-minute change','The comparison includes the top pick and all other eligible members. Each period counts once.',cases,pct,['Leader','Equal mix'],i=>{
  const x=a[i],selected=x.cases[options.deduction];
  reading(x.name||'No selection',x.stamp);
  note(({empty:'None of the five cleared the checks at selection.',missing:'Some required readings were absent or failed validation. A prior selection remains visible.',single:'Only one eligible member. It has no peer comparison.',paired:'All required public prices were recorded.'})[x.state]);
  if(x.errors.length)$('details').append(node('p',x.errors.length+' unavailable readings. First reason · '+String(x.errors[0][2]).replace(/_/g,' ')+'.','note'));
  const yes=(v)=>v==null?'—':v+'/12';
  lines([['Earlier move',pct(x.before)],['Move during wait',pct(x.waiting)],['YES at selection',yes(x.decision)],['YES at entry',yes(x.entry)],['Both ballots passed',label(x.kept)],['Order size and vote checks',label(x.necessary)]]);
  if(selected){
    $('details').append(node('h3','After the wait'));
    lines([['Leader',pct(selected.leader),which(selected.leader)],['Equal mix',pct(selected.equal)],['Advantage',x.state==='paired'?pp(selected.gap):'—'],['Displayed minimum',x.min_entry==null?'Unknown':num(x.min_entry,2)+' USDT']]);
    $('details').append(node('h3','Eligible members'));
    lines(x.peers.map(asset=>[asset,pct(selected.peers[asset]),which(selected.peers[asset])]));
  }
 });
 const standard=(g.criteria==='met'?'All six blocks cleared.':g.criteria==='failed'?'At least one full block failed.':'The blocks are incomplete.')+' '+g.blocks.length+' of six blocks contain both comparisons. '+g.bad.length+' missed the positive-return or peer requirement.';
 explainer('Did it repeat at 0.20%?',standard+' The conclusion stays fixed at the original cost. The second watchlist is a separate check.');
 let y=g.flags;
 explainer('What if the vote had to stay above nine?',y.n?'At the 0.20% charge the '+y.n+' repeated passes averaged '+pct(y.leader)+'. Their average advantage over the eligible group was '+pp(y.gap)+'. A positive result can still fall below the market minimum.':'No ranked comparison had a passing vote at both times. The ranking test can still tell us how the price moved.');
 method('The price study uses public USDT quotes from the nine voting groups. All five names in a list must have consistent evidence at all four stages. A single eligible member cannot tell us whether ranking helped.',
 'We rank by the midpoint move from the first reading to the second. We wait for the next reading to enter at the ask and use the following bid to estimate a sale. A midpoint averages the prices buyers and sellers display. All returns use the selected one-time deduction on the sale.',
 'A persistent signal requires at least ten YES votes, both risk checks and no unfinished votes at decision and entry. The size check also asks whether 82¢ fits both displayed minimums and quantities at dollar parity. This cannot authorize a Jupiter trade.',
 'Both scheduled sequences in each of the six blocks need to be complete. In every block, the average after costs and its advantage against equal allocation must be positive. A full block with a nonpositive result fails the check. Missing blocks prevent a pass.');
}