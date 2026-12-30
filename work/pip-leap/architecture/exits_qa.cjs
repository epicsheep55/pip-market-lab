const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict'),{pathToFileURL}=require('node:url')
const mode=process.argv[2],pub=process.argv.includes('published')
assert.ok(['First','Both'].includes(mode))
const dir=pub?path.resolve('../../../outputs/Pip-Leap/Exits',mode):path.resolve('exit_lab','reviewed-'+mode)
const data=JSON.parse(fs.readFileSync(path.join(dir,'Exits.json'),'utf8'))
const url=pathToFileURL(path.join(dir,'Exits.html')).href
async function check(b,w){
 const c=await b.newContext({viewport:{width:w,height:1024},offline:true,locale:'en-US',serviceWorkers:'block'})
 const p=await c.newPage(),errs=[],req=[]
 p.on('request',r=>req.push(r.url()))
 p.on('pageerror',e=>errs.push(e.message))
 p.on('console',e=>{if(e.type()==='error')errs.push(e.text().slice(0,127))})
 p.setDefaultTimeout(10000)
 await p.goto(url)
 assert.deepEqual(errs,[])
 assert.deepEqual(await p.evaluate(()=>JSON.parse(document.getElementById('data').textContent)),data)
 if(process.argv.includes('shots')&&[390,1366].includes(w))await p.screenshot({path:path.resolve('exit_lab/'+mode+'-'+w+'.png'),fullPage:true})
 const metrics=await p.evaluate(d=>{
  const e=id=>document.getElementById(id),need=(x,m)=>{if(!x)throw Error(m)}
  const set=(k,v,disp=false)=>{const o=e(k);o.value=v;if(disp)o.dispatchEvent(new Event('change'))}
  const sizes=()=>{
    need(document.documentElement.scrollWidth<=innerWidth+2,'width '+innerWidth)
    need(!/undefined|NaN|\bnull\b|Infinity/.test(document.body.innerText),'number')
    for(const obj of document.querySelectorAll('body,header,main,h1,h2,summary,.card,.measure,.line,.track,label,select,strong,b,li,p,.controls,article,.brand,.columns,#terminal div')){
     need(!obj.clientWidth||obj.scrollWidth<=obj.clientWidth+2,obj.tagName+' '+obj.textContent.slice(0,47)+' '+obj.scrollWidth+' > '+obj.clientWidth)
    }
  }
  const cents=(v,n)=>(v<0?'−':v>0?'+':'')+Math.abs(v*100).toFixed(n)+'¢'
  sizes()
  document.querySelector('details').open=true
  let sets=0,tot=0
  for(const s of d.summary)for(const mode of ['standard','stress']){
   set('rule',s.rule);set('block',s.part);set('rent',s.existing?'existing':'new');set('stress',mode,true)
   const rows=d.records.filter(o=>o.rule===s.rule&&o.existing===s.existing&&(s.part==='both'||o.part===s.part)&&o.status==='ready')
   need(e('entry').options.length===rows.length&&rows.length===s.common,'group')
   need(e('ledger').hidden===(s.common===0),'empty')
   if(s.common)need(!/[−-]/.test(e('question').textContent),'double negative')
   need(e('steps').children.length===(s.common?4:0),'panels')
   for(const v of e('steps').children){
     const rec=s[mode][v.dataset.method]
     need(v.querySelector('strong').textContent===cents(rec.mean,2),'delta')
     need(v.querySelector('small').textContent===rec.wins+' / '+rows.length+' positive','wins')
   }
   sizes()
   sets++
   for(const [i,r] of rows.entries()){
     set('entry',String(i),true)
     const a=Array.from(e('detail').querySelectorAll('.money'))
     need(a.length===2&&e('detail').textContent.includes(r.entry.asset),'entry')
     for(const [j,name]of ['original','staged'].entries()){
      const x=r[mode].results[name]
      need(a[j].textContent===cents(x.net/1e11,4),'money')
      need(a[j].parentElement.querySelectorAll('li').length===x.sales.length,'sales')
     }
     tot++
   }
   sizes()
  }
  return {sets,tot,links:Array.from(document.links,a=>a.getAttribute('href'))}
 },data)
 assert.equal(metrics.sets,mode==='First'?20:60)
 assert.equal(metrics.tot,data.records.filter(r=>r.status==='ready').length*(mode==='First'?2:4))
 for(const name of metrics.links)assert.ok(path.basename(name)===name&&fs.statSync(path.join(dir,name)).isFile())
 assert.deepEqual(errs,[])
 assert.deepEqual(req,[url])
 console.log(w,metrics.sets,metrics.tot,'ok')
 await c.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await check(b,w)}).catch(e=>{console.error(String(e.stack).slice(0,789));process.exitCode=1})
