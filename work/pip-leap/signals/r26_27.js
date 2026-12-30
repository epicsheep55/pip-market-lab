function syntheticAudit(){
  let count=0
  function check(value){if(!value) throw Error('Case '+(count+1)); count++}
  // Nine complete group lists, original freeze receipt 1000. Missing group is unresolved.
  // Each vote string has fixed role positions, with two mandatory positions first.
  const y='Y'.repeat(12)
  const groups=[[['AUSDC',y.slice(0,10)+'NN',999n]],[['XUSDT',y.slice(0,11)+'N',50n]],
    [['ZUSDC',y.slice(0,11)+'N',50n]],[['DUSDT',y.slice(0,11)+'N',49n]],
    [['EUSDT','N'+y.slice(1),9999n]],[['FUSDT',y.slice(0,11)+'W',9999n]],[],[],[]]
  function select(g){
    if(g.length!==9||g.some(a=>!Array.isArray(a)))return 'unknown'
    let seen=new Set(), pool=[]
    for(let [pair,v,u] of g.flat()){
      if(seen.has(pair))return 'unknown'
      seen.add(pair)
      let n=v.split('Y').length-1
      if(/^YY[YN]{10}$/.test(v)&&n>=10)pool.push({pair,n,u})
    }
    const beats=(a,b)=>a.n!==b.n?a.n>b.n:a.u!==b.u?a.u>b.u:a.pair<b.pair
    return pool.find(b=>!pool.some(a=>beats(a,b)))?.pair??'empty'
  }
  check(select(groups)==='XUSDT')
  check(select(groups.slice().reverse())==='XUSDT')
  check(select(groups.slice(1))==='unknown')
  check(select(groups.map(()=>[]))==='empty')
  check(select([...groups.slice(0,8),groups[1]])==='unknown')
  // Fixed synthetic identity. Observer is source-side observation time preceding receipt.
  // Each event is an atomic frame. Conflicting same-symbol entries fail that frame.
  const id=['B','X','USDT','XUSDT']
  const q=(s,r,a=100,b=98,edits={})=>({s,r,a,b,obs:r,expiry:r,id,...edits})
  function first(events,target,cutoff,side){
    const good=x=>target<=x.s&&x.s<=target+90&&x.s<=x.obs&&x.obs<=x.r&&
      x.r<=Math.min(target+120,cutoff,x.expiry)&&id.every((v,i)=>v===x.id[i])&&
      x.a>x.b&&x.b>0&&Number.isFinite(x.a)
    const x=events.filter(good).sort((a,b)=>a.r-b.r)[0]
    if(!x)return cutoff<target+120?'pending':'missing'
    if(events.some(t=>t.r===x.r&&t.id[3]===id[3]&&
      (t.s!==x.s||t.a!==x.a||t.b!==x.b||!good(t))))return 'conflict'
    return x[side]
  }
  const ask=[q(1060,1061,104,103,{id:['A','X','USDT','XUSDT']}),
    q(1065,1080,95,94),q(1075,1076,100,99),q(1062,1181,85,84)]
  check(first(ask,1060,1181,'a')===100)
  check(first(ask.slice().reverse(),1060,1181,'a')===100)
  const bid=q(1990,2020)
  const exit=(events,t=2020)=>first(events,1900,t,'b')
  check(exit([bid])===98)
  check(exit([bid],2019)==='pending')
  check(exit([bid,bid])===98)
  for(const change of [{s:1991},{r:2021},{obs:1989},{obs:2021},{expiry:2019},
    {id:['A','X','USDT','XUSDT']},{id:['B','X','USDC','XUSDC']},
    {id:['B','XU','SDT','XUSDT']},{b:100}])check(exit([{...bid,...change}])==='missing')
  check(exit([bid,{...bid,b:79}])==='conflict')
  check(exit([bid,{...bid,id:['B','XU','SDT','XUSDT']}])==='conflict')
  check(exit([q(1900,1900,99,99),bid])===98)
  const ret=(a,b)=>100*(.998*b/a-1)
  const delta=ret(99,98)-ret(100,98)
  check(Math.abs(delta-99.8*98/(100*99))<1e-11)
  check(ret(99,98)<0&&delta>0)
  check(35*1200+1020===43020)
  return {checks:count,selected:select(groups),delayedMinusOriginalPP:delta}
}
console.log(syntheticAudit())
