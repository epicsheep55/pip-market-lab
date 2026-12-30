const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict'),{pathToFileURL}=require('node:url')
const mode=process.argv[2], root=mode==='published'?path.resolve('../../../outputs/Pip-Leap/Duration'):path.resolve('duration',mode)
assert.ok(/^(?:fixture[0-2]|preview|published)$/.test(mode))
const doc=JSON.parse(fs.readFileSync(path.join(root,'Findings.json'),'utf8'))
const url=pathToFileURL(path.join(root,'Duration.html')).href
async function test(b,w){
 const c=await b.newContext({viewport:{width:w,height:w<700?860:1080},offline:true,locale:'en-US',serviceWorkers:'block'})
 const p=await c.newPage(),errors=[],requests=[]
 p.on('pageerror',e=>errors.push(e.message))
 p.on('console',e=>{if(e.type()==='error')errors.push(e.text().slice(0,160))})
 p.on('request',r=>requests.push(r.url()));p.setDefaultTimeout(16000)
 await p.goto(url,{waitUntil:'load'});await p.evaluate(()=>document.fonts.ready);assert.deepEqual(errors,[])
 if(process.argv.includes('shots')&&[1366,390].includes(w))await p.screenshot({path:path.resolve('duration/'+mode+'-'+w+'.png')})
 const result=await p.evaluate(report=>{
  const get=k=>document.getElementById(k),check=(t,msg)=>{if(!t)throw Error(msg)}
  const data=JSON.parse(get('records').textContent)
  check(JSON.stringify(report.results)===JSON.stringify(data.results),'report mismatch')
  function fit(){
   for(const v of document.querySelectorAll('html,body,.wrap,.line,.tile,.panel,.horizon,select,.graphs,.ticket,.ticket>div,.params,.key,button,h1,h2,.ruler,footer')){
    check(!v.clientWidth || v.scrollWidth<=v.clientWidth+2,'overflow '+v.tagName+' '+v.className+' '+v.innerText.slice(0,47))
   }
   check(!/undefined|NaN|Infinity/.test(document.body.innerText),'undefined content')
  }
  const value=(id,v)=>{get(id).value=String(v);get(id).dispatchEvent(new Event('change'))}
  const nums=s=>[...get(s).querySelectorAll('button')]
  let cases=0,rows=0
  document.querySelector('details').open=true
  for(const r of report.results){
   value('fee',r.allowance_bps)
   for(const m of ['summary','without','disjoint']){
    value('window',m)
    const eligible=new Set(Object.keys(r.by_start).map(Number).filter(k=>m==='summary'||(m==='disjoint'?[19,31,43].includes(k):k!==r.most_favorable)))
    check(r[m].starts===eligible.size && get('used').textContent===eligible.size+' / '+(m==='disjoint'?3:31),'starts')
    check(nums('schedule').length===31,'schedule')
    check(nums('schedule').filter(b=>!b.classList.contains('omitted')).length===eligible.size,'selection')
    check(get('graphs').children.length===3,'horizons')
    for(const [j,b]of nums('schedule').entries()){
     const k=j+19
     if(j%2)b.click()
     else value('choose',k)
     check(get('choose').value===String(k)&&b.getAttribute('aria-pressed')==='true','selected')
     const picks=data.picks.filter(a=>a.start===k)
     const shown=[...get('detail').querySelectorAll('article')]
     check(shown.length===picks.length,'picks')
     for(const [h,v]of picks.entries()){
      check(shown[h].textContent.includes(v.base+' / '+v.quote),'ticker')
      const values=v.returns[String(r.allowance_bps)]
      check(shown[h].querySelectorAll('strong').length===4,'missing marks')
      const labels=[...shown[h].querySelectorAll('strong')].slice(1)
      for(let u=0;u<3;u++){
       check((values[u]==null)===(labels[u].textContent==='Missing'),'missing sale')
       if(values[u]!=null){
         const n=Number(values[u].split('/')[0])
         check(labels[u].className===(n>0?'gain':n<0?'loss':''),'sign')
       }
      }
      rows++
     }
     if([0,1,3,5,30].includes(j))fit()
     cases++
    }
   }
  }
  return {cases,rows,links:[...document.links].map(x=>x.getAttribute('href'))}
 },doc)
 assert.equal(result.cases,279)
 assert.equal(result.rows,doc.sets.leaders*9)
 assert.equal(result.links.length,mode.startsWith('fixture')?0:4)
 for(const a of result.links)assert.ok(path.basename(a)===a&&fs.statSync(path.join(root,a)).isFile())
 assert.equal(requests.length,1);assert.deepEqual(errors,[])
 console.log(w,'ok',result.cases,result.rows,result.links.length)
 await c.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await test(b,w)}).catch(e=>{console.error(e.stack.slice(0,680));process.exitCode=1})
