const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict'),{pathToFileURL}=require('node:url')
const mode=process.argv[2], root=mode==='published'?path.resolve('../../../outputs/Pip-Leap/Holding'):path.resolve('holding',mode)
assert.ok(/^(?:fixture[0123]|read-[2-9]|published)$/.test(mode))
const doc=JSON.parse(fs.readFileSync(path.join(root,'Summary.json'),'utf8'))
const url=pathToFileURL(path.join(root,'Holding.html')).href
async function test(b,w){
 const c=await b.newContext({viewport:{width:w,height:w<700?860:1110},offline:true,locale:'en-US',serviceWorkers:'block'})
 const p=await c.newPage(),errors=[],requests=[]
 p.on('pageerror',e=>errors.push(e.message));p.on('console',e=>{if(e.type()==='error')errors.push(e.text().slice(0,160))})
 p.on('request',r=>requests.push(r.url()));p.setDefaultTimeout(15000)
 await p.goto(url,{waitUntil:'load'});await p.evaluate(()=>document.fonts.ready);assert.deepEqual(errors,[])
 if(process.argv.includes('shots')&&[1366,390].includes(w))await p.screenshot({path:path.resolve('holding/'+mode+'-'+w+'.png')})
 const scans=await p.evaluate(()=>{
  const node=id=>document.getElementById(id)
  const press=(id,i)=>node(id).querySelectorAll('button')[i].click()
  const nodes=id=>[...node(id).querySelectorAll('button')]
  function error(s){throw Error(s)}
  const content=n=>n.textContent
  const same=(a,b,msg)=>{if(a!==b)error(msg+' '+a+' vs '+b)}
  function fit(){
   const a=[...document.querySelectorAll('html,body,.wrap,.tiles,.panel,.tile,.panes,button,h1,h2,.track,.axis,dl,dd,dt,select,.inside,strong,div.grid')]
   const z=a.filter(v=>v.clientWidth>0&&v.scrollWidth>v.clientWidth+2)
   if(z.length)error('size '+JSON.stringify(z.slice(0,4).map(e=>[e.tagName,e.className,e.clientWidth,e.scrollWidth])))
  }
  const file=JSON.parse(content(node('data')))
  const states=['short','next','full','same']
  const result={rows:0,prices:0}
  const used=new Set()
  const pick=id=>nodes(id).filter(n=>n.getAttribute('aria-pressed')==='true').length
  fit()
  for(const scenario of ['reuse','deposit','low']){
   const cost=node('cost');cost.value=scenario;cost.dispatchEvent(new Event('change'))
   for(const [j,symbol] of ['WSOL','JUP','RAY','PYTH'].entries()){
    press('choices',j);same(pick('choices'),1,'asset')
    const initial=content(node('turn'))
    if(used.has(symbol+initial)===false&&scenario!=='reuse')error('changed fixed table')
    used.add(symbol+initial)
    for(const [i,name] of states.entries()){
     press('scheduleCards',i)
     same(pick('scheduleCards'),1,'schedule')
     const rows=file.rows.filter(x=>x.kind===name&&x.asset===symbol)
     same(nodes('plot').length,rows.length,'plot')
     same(content(node('coverage')),rows.filter(x=>x.sale!=null).length+' / '+rows.length+' priced','coverage')
     fit()
     for(let a=0;a<rows.length;a++){
      const v=rows[a];press('plot',a);same(pick('plot'),1,'time')
      const rec=content(node('receipt'));const bar=content(nodes('plot')[a])
      if(v.sale==null){
       if(!rec.includes(v.why)||!bar.includes('No price')||rec.includes('after costs'))error('missing')
      }else{
       if(!rec.includes('$'+(v.sale/1e6).toFixed(6)))error('amount')
       const tone=v.net[scenario]>0?'gain':v.net[scenario]<0?'loss':''
       same(node('receipt').querySelector('h3 span').className,tone,'cost sign')
       if(!bar.includes(content(node('receipt').querySelector('h3 span'))))error('bar text')
       result.prices++
      }
      if(a===0||a===rows.length-1)fit()
      result.rows++
     }
    }
   }
  }
  node('method').open=true
  document.querySelector('details').open=true
  fit()
  if(/NaN|Infinity|undefined/.test(document.body.innerText))error('bad value')
  return {...result,links:[...document.links].map(n=>n.getAttribute('href'))}
 })
 assert.equal(scans.rows,doc.rows.length*3)
 assert.equal(scans.prices,doc.rows.filter(v=>v.sale!=null).length*3)
 assert.equal(scans.links.length,mode.startsWith('fixture')?0:3)
 for(const a of scans.links)assert.ok(path.basename(a)===a&&fs.statSync(path.join(root,a)).isFile())
 assert.equal(requests.length,1);assert.deepEqual(errors,[])
 console.log(w,'ok',scans.rows,scans.prices,scans.links.length)
 await c.close()
}
withBrowser(async b=>{for (const w of [1366,390,1000,760,560,320])await test(b,w)}).catch(e=>{console.error(e.stack.slice(0,690));process.exitCode=1})
