const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict'),{pathToFileURL}=require('node:url')
const label=process.argv[2],live=label==='published'
assert.ok(live||/^[04-9]$/.test(label))
const loc=live?path.resolve('../../../outputs/Pip-Leap/Paths'):path.resolve('pathchoice','run-'+label)
const doc=JSON.parse(fs.readFileSync(path.join(loc,'Paths.json'),'utf8'))
const url=pathToFileURL(path.join(loc,'Paths.html')).href
async function test(browser,w){
 const c=await browser.newContext({viewport:{width:w,height:w<600?860:1100},offline:true,locale:'en-US',serviceWorkers:'block'})
 const p=await c.newPage(),errors=[],requests=[]
 p.on('pageerror',e=>errors.push(e.message));p.on('request',r=>requests.push(r.url()))
 p.on('console',e=>{if(e.type()==='error')errors.push(e.text().slice(0,145))})
 p.setDefaultTimeout(9500)
 await p.goto(url)
 await p.evaluate(()=>document.fonts.ready)
 assert.deepEqual(errors,[])
 if(process.argv.includes('shots')&&[390,1366].includes(w))await p.screenshot({path:path.resolve('pathchoice/'+label+'-'+w+'.png'),fullPage:true})
 let touched=await p.evaluate(report=>{
  const get=k=>document.getElementById(k)
  function ck(ok,msg){if(!ok)throw Error(msg)}
  const sweep=()=>{
    ck(document.documentElement.scrollWidth<=innerWidth+1,'width')
    ck(!/undefined|NaN|Infinity|\bnull\b/.test(document.body.innerText),'number')
    for(let node of document.querySelectorAll('label,select,article,#board,button,h1,h2,h3,span,strong,small,.panel,details,summary,.factline,#explain,#explain p')){
     ck(!node.clientWidth||node.scrollWidth<=node.clientWidth+2,node.tagName+' '+node.className+' '+node.textContent.slice(0,50))
    }
  }
  let arms=0,coins=0
  sweep()
  for(let section of document.querySelectorAll('details'))section.open=true
  for(let group of report.totals){
   for(let method of ['screen','price_only']){
     get('accounts').value=group.accounts;get('amount').value=String(group.plan);get('method').value=method;
     get('method').dispatchEvent(new Event('change'))
     const rows=report.comparisons.filter(r=>r.accounts===group.accounts&&r.plan===group.plan)
     const buttons=[...get('board').querySelectorAll('button')]
     const stat=group.methods[method]
     ck(rows.length===buttons.length&&buttons.length===report.series.length*3,'coverage')
     ck(get('scores').querySelector('strong').textContent===stat.paired+' / '+stat.attempts,'paired')
     for(let [idx,b]of buttons.entries()){
       const r=rows[idx];b.click();coins++
       ck(get('board').querySelectorAll('[aria-pressed=true]').length===1&&b.getAttribute('aria-pressed')==='true','focus')
       const text=get('explain').innerText;
       ck(text.includes(r.asset),'asset')
       if(r.principal!==null)ck(text.includes((r.principal/1e6).toFixed(6)),'size')
       if(r.status==='compared')ck(text.includes('Most tokens')&&text.includes('Most cash back'),'comparison')
       if(idx===0||b.classList.contains('tilt')||b.classList.contains('skip')||idx===buttons.length-1)sweep()
     }
     arms++
   }
  }
  get('primary').click();sweep()
  ck(get('accounts').value==='fresh'&&get('amount').value==='820000'&&get('method').value==='screen','reset')
  ck(get('illustration').innerText.includes('4.2540'),'old illustration')
  return [arms,coins,[...document.links].map(a=>a.getAttribute('href'))]
 },doc)
 assert.deepEqual(touched.slice(0,2),[18,18*doc.series.length*3])
 for(let f of touched[2])if(!f.startsWith('https://')&&(label!=='0'||f!=='Path-kit.zip'))assert.ok(path.basename(f)===f&&fs.statSync(path.join(loc,f)).isFile())
 assert.deepEqual(errors,[]);assert.deepEqual(requests,[url])
 console.log(w,'ok',touched.slice(0,2))
 await c.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await test(b,w)}).catch(e=>{console.error(e.stack.slice(0,670));process.exitCode=1})
