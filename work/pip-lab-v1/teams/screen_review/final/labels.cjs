'use strict';
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const page=fs.readFileSync(path.resolve(__dirname,'../../../../../outputs/Pip-Lab/Lab.html'),'utf8')
const source=page.match(/<script>(.*?)<\/script>/s)[1]
const model=page.match(/<script id="data" type="application\/json">(.*?)<\/script>/s)[1]
class Node {
  constructor(){this.children=[];this.style={};this.dataset={};this.attributes={};this.classList={add(){}};this.textContent=''}
  append(...items){this.children.push(...items)}
  replaceChildren(...items){this.children=items}
  insertBefore(item,before){this.children.splice(this.children.indexOf(before),0,item)}
  setAttribute(k,v){this.attributes[k]=v}
  get lastChild(){return this.children.at(-1)}
}
const nodes=new Map(), bars=[new Node(),new Node()]
const get=k=>{if(!nodes.has(k))nodes.set(k,new Node());return nodes.get(k)}
get('data').textContent=model
const context={document:{getElementById:get,createElement:()=>new Node(),querySelectorAll:s=>s==='#splitbar i'?bars:[]}}
const setup=source.slice(0,source.indexOf("  $('group').onchange="))
vm.runInNewContext(setup+"\nObject.assign(globalThis,{data,split,amounts,decision,overall,graph,longDetail,timePlot,choose:(b,a)=>{basket=b;who=a},view:(b,a,p,c)=>{basket=b;who=a;period=p;cost=c},duration:(b,f)=>{set96=b;fee96=f}})\n})()",context,{timeout:2000})
const data=context.data
const children=id=>get(id).children.map(c=>c.children.map(t=>t.textContent))
const labels=['100 closes in each period','All three outcomes known','Ahead of cash in both periods','Ahead of holding SOL in both','Positive without the best sale in each','Positive at higher costs in the later period']
const stats={zeroLoss:0,belowTenth:0,previouslyMasked:0,captionDateOnly:0,gate_labels:0,unknown_stress_labels:0,open_replay_labels:0,allocations:0,loss_points:0,masked_positive_losses:[],direction:[],sales_checked:0}
for(const [group,screen] of Object.entries(data.screens)) {
  for(let a=0;a<12;a++) {
    context.choose(group,a+1);context.decision()
    const rows=children("gateChecks")
    for(let i=0;i<6;i++) {
      assert.ok(rows[i][0].startsWith(labels[i]))
      const state=screen[a][i]
      assert.equal(rows[i][1],state===true?'Passed':state===false?'Failed':'Unknown')
      stats.gate_labels++
      if(state===null){assert.equal(i,5);stats.unknown_stress_labels++}
    }
  }
}
context.overall()
for(let i=0;i<6;i++) {
  const summary=children('gateCount')[i+1]
  assert.equal(summary[0],labels[i])
  for(const [k,group] of ['majors','solana'].entries())assert.equal(summary[k+1],data.screens[group].filter(r=>r[i]===true).length+' / 12')
}
for(const [key,records] of Object.entries(data.views)) {
  const [basket,phase,cost]=key.split('/')
  for(const row of records)if(row.net===null) {
    context.view(basket,row.id,phase,cost)
    get("slider").value=1000
    context.graph()
    assert.equal(get("net").textContent,"Open")
    assert.ok(get("snapshot").textContent.includes(new Date(row.unresolved.unknown*1000).toISOString().slice(0,16).replace('T',' ')+" UTC"))
    assert.ok(get("totalLabel").textContent.includes("exit missing"))
    stats.open_replay_labels++
  }
}
const dollars=n=>'$'+(n/1e6).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2})
for(const [high,values] of data.levels) {
  for(const [name,g] of Object.entries(values)) {
    assert.equal(context.amounts(high)[name],g)
    stats.allocations++
    get('formula').value=name;get('balance').value=high/1e6
    for(let loss=0;loss<=100;loss++) {
      get('lossPc').value=loss
      context.split()
      const lost=Math.floor((g*loss+50)/100)
      const pockets=children('pockets'),remaining=children('leftAfter')
      assert.equal(pockets[0][1],dollars(g));assert.equal(pockets[1][1],dollars(high-g))
      assert.equal(remaining[0][1],dollars(high-lost));assert.equal(remaining[1][1],dollars(g-lost))
      assert.equal(remaining[0][2],dollars(high-g)+' in Core')
      if(lost>0 && remaining[1][2]==='0.0% total loss')stats.masked_positive_losses.push({peak:high/1e6,rule:name,growthLossPct:loss,lostMicro:lost,actualPct:100*lost/high,totalRemaining:remaining[0][1]})
      const tenths=Math.floor((lost*2000+high)/(2*high))
      const tiny=lost>0 && 1000*lost<high
      const precise=tiny?'<0.1':String(Math.floor(tenths/10))+'.'+String(tenths%10)
      assert.equal(remaining[1][2],precise+'% total loss')
      if (lost===0)stats.zeroLoss++
      if (tiny)stats.belowTenth++
      if (lost>0 && lost*2000<high)stats.previouslyMasked++
      assert.equal(get('pcText').textContent,String(loss)+'%')
      if (loss<100)assert.ok(get('zero').textContent.includes('Growth absorbs the '+dollars(lost)+' loss.'))
      stats.loss_points++
    }
  }
}
for(const h of ['',7.99,100000.01,'NaN']) {
  get('balance').value=h;context.split()
  assert.equal(get('splitbar').style.visibility,'hidden')
  assert.equal(get('leftAfter').children.length,0)
  assert.equal(get('compareSplit').children.length,0)
}
for(const g of ['all','omit_ZEC'])for(const f of ['lower','standard','stress']){
  context.duration(g,f)
  context.longDetail()
  const book=data.longer[g+'/'+f],other=data.longer[(g==='all'?'omit_ZEC':'all')+'/'+f]
  const difference=data.longer['all/'+f].net-data.longer['omit_ZEC/'+f].net
  const expected='excluding ZEC leaves '+dollars(Math.abs(difference))+(difference>=0?' less.':' more.')
  assert.ok(get('delta96').textContent.includes(expected))
  assert.ok(get('delta96').textContent.endsWith(book.best.slice(0,-4)+'.'))
  assert.equal(get('comp96').textContent,g==='all'?'No ZEC':'All seven')
  const comp=children('cause96')[3]
  assert.equal(comp[0],g==='all'?'Re-run without ZEC':'Re-run with ZEC')
  assert.equal(comp[1],dollars(8000000+other.net))
  assert.equal(get('equity96').textContent,dollars(8000000+book.net))
  assert.equal(get('point96').max,book.positions.length)
  stats.direction.push({universe:g,cost:f,label:get('delta96').textContent,comparison:comp})
  for(let n=1;n<=book.positions.length;n++){
    const [time,settled,sym,net,reason]=book.positions[n-1]
    get('point96').value=n;context.timePlot()
    const stamp=get('stamp96').textContent
    const iso=new Date(time*1000).toISOString()
    assert.ok(stamp.startsWith('Sale '+n+' / '+book.positions.length+' · '+iso.slice(0,10)))
    assert.equal(stamp,get('point96').attributes['aria-valuetext'])
    if (!stamp.includes(iso.slice(0,16).replace('T',' '))) stats.captionDateOnly++
    assert.ok(stamp.includes((net<0?'−':net>0?'+':'')+(Math.abs(net)>=10000?'$':'')))
    assert.ok(stamp.includes(sym.slice(0,-4)+' / USDT'))
    assert.ok(stamp.endsWith(reason==='time'?'Time limit':'Stop'))
    assert.equal(get('equity96').textContent,dollars(settled))
    stats.sales_checked++
  }
}
assert.equal(stats.sales_checked,900)
assert.equal(stats.loss_points,4545)
assert.equal(stats.gate_labels,144)
assert.equal(stats.open_replay_labels,26)
assert.equal(stats.unknown_stress_labels,5)
assert.equal(stats.previouslyMasked,10)
assert.equal(stats.belowTenth,26)
assert.equal(stats.zeroLoss,45)
assert.equal(stats.masked_positive_losses.length,0)
stats.status='PASS'
fs.writeFileSync(path.join(__dirname,'labels.json'),JSON.stringify(stats,null,2)+'\n')
console.log(JSON.stringify(stats,null,2))
