function testControls(){
  // Synthetic only. Labels are ranks on six predeclared distinct non-SOL names.
  let n=0
  function demand(b){if(!b)throw Error("Synthetic invariant "+n);n++}
  const tabs=[['BNB','BTC','ETH','TAO','XRP','ZEC'],['BONK','JUP','ORCA','PYTH','RAY','WIF']]
  const cycle=(a,k)=>a.map(x=>(x+k)%6)
  const clock=(y,m)=>12*(y-2020)+m-1
  const stages=a=>a.map((x,j)=>j===0||x!==a[j-1])
  const same=(a,b)=>a.length===b.length&&a.every((x,j)=>x===b[j])
  const all=[0,1,2,3,4,5]
  for(const names of tabs){
    demand(same(names,[...names].sort()))
    demand(new Set(names).size===6&&!names.includes('SOL'))
  }
  // All 6^4 sequences of desired holdings. Switch indications survive
  // every fixed label shift, irrespective of future stops.
  for(let q=0;q<6**4;q++){
    const picks=[0,1,2,3].map(i=>Math.floor(q/6**i)%6)
    const paths=all.map(k=>cycle(picks,k))
    for(const values of paths)demand(same(stages(values),stages(picks)))
    for(let i=0;i<4;i++){
      demand(new Set(paths.map(x=>x[i])).size===6)
      demand(paths.slice(1).every(x=>x[i]!==picks[i]))
    }
  }
  demand(clock(2026,1)===clock(2025,12)+1)
  demand(clock(2026,2)-clock(2025,12)===2)
  const H=3600000
  const query=(y,m)=>Date.UTC(y,m-1,1)/H
  const ranges=[]
  for(const [y0,m0,y1,m1] of [[2024,8,2026,8],[2025,2,2026,12],[2025,2,2026,8]]){
    const begins=query(y0,m0),ends=query(y1,m1)
    const count=clock(y1,m1)-clock(y0,m0)
    const moments=[]
    const phases=all.map(()=>[0,0,0,0,0,0])
    for(let j=0;j<count;j++){
      const s=query(y0,m0+j)
      const window=Array.from({length:169},(_,k)=>s-169+k)
      demand(window[0]===s-169&&window[168]===s-1)
      demand(new Set(window).size===169&&window.every(h=>h<s))
      demand(s+1<ends)
      moments.push(s+1)
      const ids=all.map(k=>(clock(y0,m0+j)+k)%6)
      demand(new Set(ids).size===6)
      ids.forEach((id,k)=>phases[k][id]++)
    }
    demand(moments[0]===begins+1)
    demand(moments.every((x,j)=>!j||x>moments[j-1]+169))
    for(const phase of phases)demand(Math.max(...phase)-Math.min(...phase)<=1)
    ranges.push({start:[y0,m0],end_exclusive:[y1,m1],months:count,days:(ends-begins)/24,phases})
  }
  demand(same(ranges.map(r=>r.months),[24,22,18]))
  demand(ranges[2].days===546)
  // Synthetic integer variation checks. They do not resolve the yet-to-be
  // frozen convention for converting public prices into scaled returns.
  function scatter(a){
    demand(a.length===168)
    let s=0n,v=0n
    for(const x of a){let b=BigInt(x);s+=b;v+=b*b}
    return BigInt(a.length)*v-s*s
  }
  const flat=Array(168).fill(0)
  const move=flat.map((_,j)=>j%2===0?1:-1)
  demand(scatter(flat)===0n)
  demand(scatter(flat.map(()=>-3))===0n)
  demand(scatter(move)>0n)
  demand(scatter(move)===scatter(move.map(x=>x-5)))
  demand(scatter(move)===scatter(move.map(x=>-x)))
  demand(scatter(move.map(x=>7*x))===49n*scatter(move))
  demand(scatter([1,...Array(167).fill(0)])===167n)
  demand(scatter([...Array(167).fill(0),1])===167n)
  return {checks:n,label_paths:1296,shifts_per_path:6,names:tabs,ranges,
          caveat:'Only synthetic labels, archive calendars and algebra. No source data or realized results.'}
}
export default testControls
