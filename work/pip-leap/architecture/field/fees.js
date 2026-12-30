function feeComparison(h){
 const a=h.later,b=h.pairs,c=h.checked,flip=a.groups.switch
 const panel=node('article',null,'feePanel panel')
 panel.id='feeSavings'
 const tag=node('span','Fixed comparison · Cash held for accounts excluded','eyebrow')
 const title=node('h2','Would a lower network fee change the result?')
 const why=!a.n?'No later minimum was available across these '+h.count+' scheduled examples. We cannot tell whether a smaller charge would have changed a result.':
  'Lowering the fee from 50,000 to 5,000 lamports each way would turn '+flip+' of '+a.n+' priced examples from a loss or break-even into a gain. '+h.missing+' of '+h.count+' later estimates were missing.'
 panel.append(tag,title,node('p',why))
 const guide='This comparison always uses the same token quantity and the later minimum sale. It assumes the token accounts already exist. These fee amounts are examples. The network could charge a different amount.'
 panel.append(node('p',guide,'note'))
 if(a.n){
  const columns=node('div',null,'chargeColumns'),outcomes=node('div'),effect=node('div')
  outcomes.append(node('h3','Where the estimates landed'))
  lines([['Flat or down at zero network fees',a.groups.flat],['Ahead at zero, short at 5,000',a.groups.tiny],['Ahead at 5,000 but not 50,000',flip],['Ahead at both modeled fees',a.groups.gain]],outcomes)
  effect.append(node('h3','Sum of changes across '+a.n+' examples'))
  lines([['No network fees',cents(a.free.total),which(a.free.total)],['5,000 lamports each way',cents(a.low.total),which(a.low.total)],['50,000 lamports each way',cents(a.normal.total),which(a.normal.total)],['5,000 without the best result',a.n>1?cents(a.low.trimmed):'Need two',which(a.low.trimmed)]],effect)
  columns.append(outcomes,effect)
  panel.append(columns)
  const more=node('details'),gate=node('summary','Which estimates also had enough evidence at the start?')
  more.append(gate)
  const checked= !c.n?'None of those examples also met all three opening bounds.':
   c.n+' of those pairs cleared the opening cost, size and stop bounds at 50,000 lamports. '+c.groups.switch+' changed from flat or down to a gain at the lower fee.'
  more.append(node('p',b.n+' of '+a.n+' later prices also had an immediate estimate 18–22 minutes earlier. '+checked))
  if(c.groups.switch){
   more.append(node('p',c.groups.switch+' fee-sensitive results came from '+c.assets+' assets across '+c.periods+' blocks. Adding a new token account would leave '+h.one_account+' above zero with room under the opening limits. '+h.both_passed+' had two complete public approvals. '+h.unobserved+' lacked public vote evidence.'))
  }
  more.append(node('p','Even using the larger indicated sale instead of the minimum, '+a.stated_flat+' of '+a.n+' failed to beat the original 62¢ before network charges. Each example starts fresh. Adding the changes shows the cost difference across tests, without compounding or assuming a trade.'))
  if(h.ties)more.append(node('p',h.ties+' of the changed examples broke even at 50,000 before becoming positive at 5,000.'))
  more.append(node('p','Paying the lower charge twice saves 0.55161¢ per example if the prices and timing are unchanged. A smaller network fee could also affect whether a trade goes through.'))
  const v=h.availability
  more.append(node('h3','Availability across '+h.count+' observations'))
  lines([['No purchase quantity',v.no_lot],['Quantity but neither sale',v.neither],['Only immediate sale',v.first],['Only later sale',v.later],['Both estimates',v.both]],more)
  more.append(node('h3','Opening checks at each fee'))
  lines(h.opening.map(s=>[num(s.fee)+' lamports',s.openings+' passed · '+s.followed+' priced later']),more)
  if(c.n){
   more.append(node('h3','Does one period account for the gain?'))
   more.append(node('p','Only the '+c.n+' matched cases passing the stricter opening checks enter this comparison. Each row leaves out one three-hour period. The amounts show the sum with 5,000 lamports each way.'))
   const intro=[['All included',cents(h.sums.low),which(h.sums.low)]]
   const states=h.omit.slice(0,Math.floor(h.count/2)).map((e,i)=>['Omit '+at(1798398000+i*10800),e.n?cents(e.low):'No prices',which(e.low)])
   lines(intro.concat(states),more)
   const status=h.stable===true?'The higher fee left no gain and the lower fee produced a positive sum in every comparison.':h.stable===false?'The lower fee did not turn a nonpositive sum into a gain that survived every omission.':'The check needs all six periods closed and at least two represented in the opening sample.'
   more.append(node('p',status+(h.complete?'':' Coverage is incomplete. The full plan remains unresolved.')))
  }
  panel.append(more)
 }
 $('bottom').prepend(panel)
}
