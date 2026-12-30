(()=>{
 const fee=$('pilotCost')
 const d0=d.holding
 function render(){
  const c=d0.cases[fee.value],e=c.short,l=c.day
  for(const [id,z,m] of [['pilotEarly',e,'pilotWinnersShort'],['pilotDay',l,'pilotWinnersDay']]){
   $(id).textContent=pct(z.mean);$(id).className=cls(z.mean)
   $(m).textContent=z.wins+' of 8 above cash'
  }
  $('pilotExplanation').textContent=c.better+' of 8 did better at the longer hold. They shared one market day. A separate two-year test of seven conditions lost its average gain when the start dates shifted by one day.'
  const row=(cells,head=false)=>{
   const el=node('div','','pilotLine')
   el.setAttribute('role','row')
   for(const [i,v]of cells.entries()){
    const num=typeof v==='number'
    const q=node('span',num?pct(v):v,num?cls(v):'')
    q.setAttribute('role',head?'columnheader':i?'cell':'rowheader')
    el.append(q)
   }
   return el
  }
  $('pairedList').replaceChildren(row(['Coin','Votes','~15 min','1 day'],true),...d0.choices.map((z,i)=>row([z.name,z.yes+'/12',e.returns[i],l.returns[i]])))
  $('pilotDetail').textContent='We used the original ask and the bid at each sale time. This selector changes only the eight-coin example. Omitting the best one-day result leaves an average of '+pct(l.less)+'.'
 }
 fee.onchange=render
 render()
})()
;(()=>{
 const group=$('sizePair'),cost=$('sizeCharge')
 const ui=n=>(n>0?'+':n<0?'−':'')+Math.abs(n/100).toFixed(3)+'%'
 function show(){
   const card=d.sizes.cards[Number(group.value)],q=card.costs[Number(cost.value)]
   const [x,y]=card.pair
   const boxes=card.pair.map((v,i)=>{
     const item=node('div'),cap=q.cap[i],eligible=q.affordable[i]
     item.append(node('strong',v+'¢ · '+(i?'reference':'smaller amount')),
       node('b',q.positive[i]+' of '+q.priced+' up'),
       node('span','Median change '+ui(q.medians[i])),
       node('small',eligible.priced+' of '+q.priced+' also fit with modeled deposits, '+eligible.positive+' of those up'))
     return item
   })
   $('sizeBody').querySelector('.sizeStats').replaceChildren(...boxes)
   const [small,large]=q.opposite
   const changed=small+large
   $('sizeDifference').textContent=(changed===0?'Both amounts agreed on which cases gained.':changed===1&&large===1?'One '+y+'¢ estimate gained while its '+x+'¢ counterpart lost.':'Only one amount gained in '+changed+' comparisons.')+(q.charge?' The same network charge takes a larger share of a smaller purchase.':' The remaining costs come from the pools and rounding.')
   const line=(v,i)=>q.cap[i].with_deposit+' fit at '+v+'¢'
   $('sizeCap').textContent='Before checking the sale, '+q.cap[0].opening_marks+' routes had the opening SOL price needed for a cost estimate. All fit under 82¢ with existing accounts. With a modeled token deposit and an extra wrapped SOL deposit on indirect routes, '+line(x,0)+' and '+line(y,1)+'. Deposits tie up cash. We kept them separate from fees.'
 }
 group.onchange=show;cost.onchange=show;show()
})()
;(()=>{
 const destinations=new Map([['#riskGate',$('riskGate')],['#startup',$('startup')],['#sizes',$('sizes')]])
 function reveal(){
   const box=destinations.get(location.hash)
   if(!box)return
   box.open=true
   box.scrollIntoView({block:'start'})
 }
 for(const a of document.querySelectorAll('.quickLinks a[href^="#"]')){
  if(!destinations.has(a.hash))continue
  a.addEventListener('click',()=>{
   if(location.hash===a.hash)reveal()
  })
 }
 addEventListener('hashchange',reveal)
 if(destinations.has(location.hash))requestAnimationFrame(reveal)
})()

