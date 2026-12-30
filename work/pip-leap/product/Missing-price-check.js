/* Static self-check for Missing-price.html. It receives the file text as an argument.
   Synthetic examples only. Never loaded by the document. */
function auditMissingPrice(html) {
  let checks=0
  const ok=(value,label)=>{if(!value)throw new Error(label); checks++}
  const integer=n=>Number.isSafeInteger(n)&&n>=0&&!Object.is(n,-0)
  const no=fn=>{try{fn()}catch{return true}return false}
  // In this illustration each item has one fixed time, side, amount and currency per mark.
  const expect=['X-start','X-end','Y-start','Y-end']
  const mark=(key,amount)=>({study:'public',key,unit:'USD-micro',sameTerms:true,amount})
  const marks=[mark('X-start',420000),mark('X-end',422000),mark('Y-start',420000),mark('Y-end',422000)]
  function publicExample(rows,assumedFee=3000) {
    const records=rows.filter(r=>r.study==='public')
    if(records.some(r=>r.order!=null||r.debit!=null)) throw Error('Contradictory public activity')
    const fields=expect.map(key=>{
      const values=records.filter(r=>r.key===key&&r.unit==='USD-micro'&&r.sameTerms===true)
      if(values.some(v=>!integer(v.amount))) return null
      const unique=new Set(values.map(v=>v.amount))
      return unique.size===1?unique.values().next().value:null
    })
    const count=fields.filter(integer).length
    const pairs=[0,2].filter(i=>integer(fields[i])&&integer(fields[i+1]))
    const changes=pairs.map(i=>integer(assumedFee)?fields[i+1]-fields[i]-assumedFee:null)
    return {count,pairs:pairs.length,changes,attempts:0,paid:0,fillRate:null}
  }
  for(let mask=0;mask<16;mask++){
    const rows=marks.filter((_,i)=>mask&(1<<i))
    const s=publicExample(rows)
    ok(s.count===rows.length,'mark count')
    ok(s.pairs===Number((mask&3)===3)+Number((mask&12)===12),'pair identities')
    ok(s.changes.every(n=>n===-1000)&&s.changes.length===s.pairs,'no invented change')
    ok(s.attempts===0&&s.paid===0&&s.fillRate===null,'no attempts')
    ok(JSON.stringify(s)===JSON.stringify(publicExample(rows.concat({study:'training',key:'X-start',debit:3000}))), 'training isolation')
  }
  const a=[marks[0],marks[1]],b=[marks[0],marks[3]]
  ok(publicExample(a).pairs===1&&publicExample(b).pairs===0,'paired and split')
  ok(publicExample(a.concat(a)).pairs===1,'duplicate pair')
  ok(publicExample(a.concat(mark('X-end',422001))).pairs===0,'conflicting pair')
  ok(publicExample([a[0],{...a[1],unit:'EUR-micro'}]).pairs===0,'different unit')
  ok(publicExample([a[0],{...a[1],sameTerms:false}]).pairs===0,'different time or amount')
  ok(publicExample(a,null).changes[0]===null,'unknown cost')
  ok(publicExample(a,0).changes[0]===2000,'documented zero cost')
  ok(publicExample([a[0],mark('X-end',0)]).changes[0]===-423000,'known zero mark is distinct')
  for(const v of [null,undefined,NaN,-0,-1,'0','',false,420000.1]) {
    ok(publicExample([a[0],mark('X-end',v)]).pairs===0,'invalid mark')
  }
  ok(no(()=>publicExample([{...a[0],order:'failed'}])),'invented order')
  ok(no(()=>publicExample([{...a[0],debit:3000}])),'invented fee')
  ok((4-publicExample(a).count)*3000===6000&&(4-publicExample(b).count)*3000===6000,'invented charges')
  // Each training example is a different imaginary record.
  // Here closed means that all flows have been accounted for in the example.
  function training({status='unknown',estimate=null,fee=null,credit=0,hold=0,paidFor=null,units=null,sold=null,proceeds=null,closed=false}) {
    if(!['unknown','failed','purchased'].includes(status)) throw Error('status')
    if([estimate,fee,credit,hold,paidFor,units,sold,proceeds].some(n=>n!==null&&!integer(n))) throw Error('unit')
    if(!integer(credit)||!integer(hold)||credit>(fee??0)) throw Error('rebate')
    if(status!=='purchased'&&[paidFor,units,sold,proceeds].some(v=>v!==null)) throw Error('unexpected fill')
    if(status==='purchased'&&(!integer(paidFor)||!integer(units)||!units)) throw Error('purchase')
    if((sold===null)!==(proceeds===null)||(sold!==null&&sold>units)) throw Error('sale')
    if(closed&&(status==='unknown'||hold>0||fee===null||(status==='purchased'&&sold!==units))) throw Error('not closed')
    const netFee=fee===null?null:fee-credit
    const knownCash=netFee===null||status==='unknown'?null:820000-netFee-(paidFor??0)+(proceeds??0)
    const remaining=units===null?null:units-(sold??0)
    return {status,estimate,netFee,knownCash,remaining,available:knownCash===null?null:knownCash-hold,
      saleValue:proceeds,final:closed?knownCash:null,change:closed?knownCash-820000:null}
  }
  const estimate=training({estimate:3000})
  const debit=training({fee:3000})
  const failed=training({status:'failed',fee:3000,closed:true})
  const purchase={status:'purchased',fee:3000,paidFor:600000,units:12}
  const open=training(purchase),zero=training({...purchase,sold:12,proceeds:0,closed:true})
  ok(estimate.estimate===3000&&estimate.netFee===null&&estimate.change===null,'fee estimate only')
  ok(debit.netFee===3000&&debit.final===null&&debit.knownCash===null,'fee does not close')
  ok(failed.final===817000&&failed.change===-3000,'paid failure')
  ok(open.remaining===12&&open.knownCash===217000&&open.saleValue===null&&open.change===null,'open inventory')
  ok(zero.remaining===0&&zero.final===217000&&zero.change===-603000,'confirmed zero')
  const sale=training({...purchase,sold:2,proceeds:200000})
  ok(sale.remaining===10&&sale.knownCash===417000&&sale.final===null,'partial disposal')
  ok(no(()=>training({...purchase,closed:true})),'missing sale')
  ok(no(()=>training({...purchase,sold:2,proceeds:200000,closed:true})),'partial is not complete')
  ok(no(()=>training({...purchase,status:'failed'})),'no fill and purchase conflict')
  ok(no(()=>training({status:'failed',closed:true})),'missing fee proof')
  ok(no(()=>training({fee:3000,closed:true})),'missing outcome')
  ok(training({status:'failed',fee:3000,credit:3000,closed:true}).change===0,'full reversal')
  ok(training({status:'failed',fee:3000,credit:2000,closed:true}).change===-1000,'partial reversal')
  ok(training({status:'failed',fee:0,hold:3000}).available===817000,'temporary hold')
  ok(training({status:'purchased',fee:3000,units:1,paidFor:100000,sold:1,proceeds:103000,closed:true}).change===0,'one fee')
  const expected={
    paired:['Public example A · No attempts','1 starts at 420,000 and ends at 422,000','assumed cost of 3,000','modeled loss of 1,000','No fee was paid','2 of 4 prices recorded. 1 of 2 comparisons possible.'],
    split:['Public example B · No attempts','only its starting price of 420,000','only its later price of 422,000','Both changes are unknown','2 of 4 prices recorded. 0 of 2 comparisons possible.'],
    estimate:['Training A · Estimate only','Charge unknown','fee of 3,000 micros','Cash change unknown'],
    debit:['Training B · Fee confirmed','Outcome unknown','Known fee of 3,000 micros. Final balance unknown.'],
    failed:['Training C · Failure confirmed','Nothing was bought','no refunds or other movements','Final cash 817,000 micros. Cash loss of 3,000 micros.'],
    open:['Training D · Purchase confirmed','Sale proceeds unknown','12 units used 600,000 micros','fee of 3,000','217,000 in cash and all 12 units','The final gain or loss is unknown.']
  }
  const cards=Array.from(html.matchAll(/<article id="([a-z]+)">([\s\S]*?)<\/article>/g),m=>[m[1],m[2]])
  ok(cards.length===6&&new Set(cards.map(c=>c[0])).size===6,'separate fragments')
  for(const [id,words] of Object.entries(expected)) {
    const card=cards.find(c=>c[0]===id)?.[1]
    for(const word of words)ok(card?.includes(word),id+' '+word)
  }
  for(const phrase of ['Public price studies · Invented examples','Zero orders attempted','A success rate for orders does not apply','invent 6,000 in fees','None describes personal account activity','would invent a loss of 603,000','A temporary hold of 3,000','net fee zero','lang="en"','default-src \'none\'','grid-template-columns:1fr','@media(max-width:39rem)','@media print','summary:focus-visible','overflow-wrap:anywhere','<details open>']) ok(html.includes(phrase),phrase)
  ok(!/<(?:script|input|img|link|button|iframe|form|object|a)\b|url\(|https?:|@import|\son\w+=|display\s*:\s*none|text-overflow\s*:\s*ellipsis/i.test(html),'static only')
  const ids=Array.from(html.matchAll(/\sid="([^"]+)"/g),m=>m[1])
  ok(ids.length===new Set(ids).size&&Array.from(html.matchAll(/aria-labelledby="([^"]+)"/g),m=>m[1]).every(id=>ids.includes(id)),'accessible references')
  return {checks,pricePatterns:16}
}

function challengeMissingPrice(html) {
  const result=auditMissingPrice(html)
  const mutations=[
  [
    "Zero orders attempted",
    "Orders unknown"
  ],
  [
    "No fee was paid",
    "3000 paid"
  ],
  [
    "modeled loss of 1,000",
    "realized loss of 1,000"
  ],
  [
    "Both changes are unknown",
    "Both lost money"
  ],
  [
    "0 of 2 comparisons possible.",
    "1 of 2 comparisons possible."
  ],
  [
    "1 of 2 comparisons possible.",
    "0 of 2 comparisons possible."
  ],
  [
    "Charge unknown",
    "No charge"
  ],
  [
    "Outcome unknown",
    "Failed"
  ],
  [
    "Final balance unknown.",
    "Final cash 817,000."
  ],
  [
    "Nothing was bought",
    "Two units bought"
  ],
  [
    "Cash loss of 3,000",
    "Profit of 3,000"
  ],
  [
    "Sale proceeds unknown",
    "Sold for zero"
  ],
  [
    "The final gain or loss is unknown.",
    "Total loss of 603,000."
  ],
  [
    "would invent a loss of 603,000",
    "proves a loss of 603,000"
  ],
  [
    "A temporary hold",
    "A final fee"
  ],
  [
    "summary:focus-visible",
    "summary:active"
  ],
  [
    "overflow-wrap:anywhere",
    "text-overflow:ellipsis"
  ],
  [
    "</article>",
    "<button>Open</button></article>"
  ]
]
  for(const [from,to] of mutations){
    if(!html.includes(from)) throw Error('Missing seed '+from)
    let rejected=false
    try{auditMissingPrice(html.replace(from,to))}catch{rejected=true}
    if(!rejected) throw Error('Escaped mutation '+from)
  }
  return {...result,rejected:mutations.length}
}
