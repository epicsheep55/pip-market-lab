function waited(){
 const w=data.wait,g=options.strength,k=options.filter,half=Number(options.scope);
 const z=w.totals[g][half],a=z[k],f=z.decision||{},eligible=g==='aligned';
 const time=k==='dual'?'two acceptable screens and a final price':'three valid market prices';
 let title='Would checking back help?';
 let lead=(!z.starts?'No qualifying starts were available for this selection. ':z.starts+' starts led to '+z.same+' same-size follow-ups. ');
 lead+=!a.n?'None had '+time+'.':a.n+' had '+time+'. The later entry averaged '+cents(a.later.net)+' after illustrative costs.';
 headline(title,lead);
 select('strength','Opening filters',[['aligned','Main sample'],['weaker','Weaker signals']]);
 const periods=[[0,'All available blocks']];
 if(w.blocks.length>3)periods.push([1,'Blocks 1–3'],[2,'Block'+(w.blocks.length===4?' 4':'s 4–'+w.blocks.length)]);
 select('scope','Study period',periods);
 select('filter','Timing comparison',[['dual','Two acceptable screens'],['marked','All three prices observed']]);
 caption('The scanner revisits a token in 5–10 minutes and checks its price again at 15–20 minutes. Counts include failed and missed returns.');
 metrics([
 ['Usable on return',num(f.recovered||0),'Failed the first check'],
 ['Usable only at first',num(f.lost||0),'Includes missing follow-ups'],
 ['Usable at both',num(f.kept||0),a.n+' timing comparisons selected'],
 ['Later entry advantage',cents(a.edge),'Mean vs earlier entry',which(a.edge)]
 ]);
 const times=w.blocks.map((r,i)=>({stamp:r.stamp,idx:i,value:r.counts[g],complete:r.complete,checks:r.checks}))
  .filter(x=>!half||(half===1?x.idx<3:x.idx>=3));
 const rows=times.map(r=>({label:loc(r.stamp),stamp:r.stamp,a:r.value?.[k].later.net??null,b:r.value?.[k].first.net??null,why:'No match'}));
 plot('Price after the wait','Cents per start','These hypothetical entries both use the same final price. The size and time limits stayed fixed.',rows,cents,['Waited','Earlier'],i=>{
  const r=times[i],e=r.value;
  reading('Block '+(r.idx+1),r.stamp);
  if(!e){note('No observations were saved for this period.');return}
  const v=e[k];
  note((r.complete?'Recorded coverage met the checks. ':'This block has gaps. ')+num(r.checks)+' public reviews included '+e.starts+' starts in this sample.');
  lines([['Follow-up appeared',e.next_rows],['Valid at the same size',e.same],['Only the later screen passed',e.decision.recovered||0],['Only the first screen passed',e.decision.lost||0],['Both passed',e.decision.kept||0],['Neither passed',e.decision.neither||0]]);
  $('details').append(node('h3','Modeled change in available cash'));
  lines([['Timing comparisons',v.n],['Earlier entry',cents(v.first.net),which(v.first.net)],['Later entry',cents(v.later.net),which(v.later.net)],['Advantage of waiting',cents(v.edge),which(v.edge)],['Later beat earlier',v.n?v.improved+' / '+v.n:'—']]);
  note('These comparisons use market prices. A better price does not confirm a sale or an affordable route.');
 });
 const rules=w.tests;
 const text=(w.passed?'All six conditions met. ':'Research conditions remain unmet. ')+w.complete+' of six full blocks passed the coverage check. '+w.totals.aligned[0].same+' same-size matches were available against a minimum of 30. '+w.totals.aligned[0].dual.n+' fully priced comparisons were available against a minimum of ten.';
 explainer('What would count as evidence?',text+' Recoveries also need to outnumber lost screens, and both halves must show a positive result and a benefit from waiting.');
 explainer('Remove the best later result',a.trim==null?'At least two measured comparisons are needed to check how much a single result matters.':'After dropping the strongest delayed result, the average later result was '+cents(a.trim)+'. Its advantage was '+cents(a.trim_edge)+' across the same remaining observations. Only the main sample with two acceptable screens can satisfy the timing test.');
 method('The main group first needs the reconstructed chain, chart, market and holder conditions plus at least two of four signals for buying, trading flow, price strength and pool stability. The weaker group missed the extra signals and serves only as a comparison.',
 'A later check must be for the identical monitored asset and market. It must retain the original provisional amount and meet the 1% impact and 95% recovery conditions. A missing next check cannot count as a recovery. The count of losses includes any missing revisit after an acceptable opening.',
 'The signal size while the wallet is disconnected can be 50¢, 75¢ or 82¢. These are research amounts. A separate illustration uses a fixed $0.724451 purchase, a combined price multiplier of 0.9680325452380952, and a $0.006129 deduction for two fees. It assumes accounts already exist.',
 'The chart uses simple changes in observed market prices and a hypothetical fee. Delayed and earlier estimates share the same later market price. Several starts can share a market. Their results cannot be added into one portfolio total.');
}