const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict'),{pathToFileURL}=require('node:url')
const mode=process.argv[2],live=process.argv.includes('published')
assert.ok(/^(?:fixture[01]|First|Both)$/.test(mode))
assert.ok(!live||mode==='First'||mode==='Both')
const root=live?path.resolve('../../../outputs/Pip-Leap/Vetoes',mode):path.resolve('vetoes',mode)
const doc=JSON.parse(fs.readFileSync(path.join(root,'Counts.json'),'utf8'))
const url=pathToFileURL(path.join(root,'Vetoes.html')).href
async function test(b,w){
 const c=await b.newContext({viewport:{width:w,height:w<700?860:1090},offline:true,locale:'en-US',serviceWorkers:'block'})
 const p=await c.newPage(),errors=[],requests=[]
 p.on('pageerror',e=>errors.push(e.message))
 p.on('console',e=>{if(e.type()==='error')errors.push(e.text().slice(0,160))})
 p.on('request',r=>requests.push(r.url()));p.setDefaultTimeout(12000)
 await p.goto(url,{waitUntil:'load'});await p.evaluate(()=>document.fonts.ready);assert.deepEqual(errors,[])
 if(process.argv.includes('shots')&&[1366,390].includes(w))await p.screenshot({path:path.resolve('vetoes/'+mode+'-'+w+'.png')})
 const res=await p.evaluate(d=>{
    const q=x=>document.getElementById(x),check=(v,t)=>{if(!v)throw Error(t)}
    const same=(x,y)=>check(x===y,'expected '+x+' vs '+y)
    const f=x=>x.toLocaleString('en-US')
    same(JSON.stringify(d),JSON.stringify(JSON.parse(q('counts').textContent)))
    let toggles=0
    for(const v of document.querySelectorAll('details'))v.open=true
    same(q('choices').children.length,d.length)
    for(const [j,x]of d.entries()){
      q('choices').children[j].click()
      same(q('choices').children[j].getAttribute('aria-pressed'),'true')
      for(const m of ['checks','mints']){
        q('measure').value=m;q('measure').dispatchEvent(new Event('change'))
        const cnt=(g,k,metric=m)=>x.counts[g][k]?.[metric]??0
        const n=cnt('base','reviews','checks')
        same(q('reviews').textContent,f(n))
        same(q('any').textContent,f(n-cnt('risk','both_passed','checks')))
        same(q('seven').textContent,f(cnt('base','seven','checks')))
        same(q('both').textContent,f(cnt('base','seven_risk_clear','checks')))
        const keys=['both_passed','rug_no','macro_no','both_no']
        for(const [k,u]of keys.entries())same(q('combos').children[k].querySelector('strong').textContent,f(cnt('risk',u)))
        for(const group of ['macro','rug','issues','roles']){
          const items=[...q(group).querySelectorAll('.reason')]
          same(items.length,group==='roles'?9:Object.keys(x.counts[group]).length)
          for(const item of items){
            const key=item.dataset.k
            same(item.querySelector('strong').textContent,f(cnt(group,key)))
            if(group==='issues')same(item.querySelector('.alone').textContent,f(cnt('single',key))+' alone')
            const width=parseFloat(item.querySelector('.track i').style.width)
            check(width>=0&&width<=100,'width')
          }
        }
        const seen=q('table').querySelectorAll('tbody tr')
        same(seen.length,10)
        for(const [i,r]of [...seen].entries())for(const [h,k]of keys.entries())same(r.children[h+1].textContent,f(cnt('cross',i+'_'+k)))
        check(!/NaN|Infinity|undefined/.test(document.body.innerText),'invalid data')
        for(const e of document.querySelectorAll('html,body,header,main,.line,.tile,.panel,button,h1,h2,.reason,table,td,th,.cols,footer,summary')){
          check(!e.clientWidth||e.scrollWidth<=e.clientWidth+2,'overflow '+e.tagName+' '+e.className+' '+e.textContent.slice(0,40))
        }
        toggles++
      }
    }
    return {toggles,links:[...document.links].map(e=>e.getAttribute('href'))}
 },doc)
 assert.equal(res.toggles,doc.length*2);assert.equal(res.links.length,mode.startsWith('fixture')?0:3)
 for(const k of res.links)assert.ok(path.basename(k)===k&&fs.statSync(path.join(root,k)).isFile())
 assert.equal(requests.length,1);assert.deepEqual(errors,[])
 console.log(w,'ok',res.toggles,res.links.length)
 await c.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await test(b,w)}).catch(e=>{console.error(e.stack.slice(0,680));process.exitCode=1})
