const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict'),{pathToFileURL}=require('node:url')
const label=process.argv[2],live=label==='published'
assert.ok(live||/^[012]$/.test(label))
const loc=live?path.resolve('../../../outputs/Pip-Leap/Ranges'):path.resolve('ranges','demo-'+label)
const doc=JSON.parse(fs.readFileSync(path.join(loc,'Ranges.json'),'utf8'))
const url=pathToFileURL(path.join(loc,'Ranges.html')).href
async function test(browser,w){
 const c=await browser.newContext({viewport:{width:w,height:w<600?860:1100},offline:true,locale:'en-US',serviceWorkers:'block'})
 const p=await c.newPage(),errors=[],requests=[]
 p.on('pageerror',e=>errors.push(e.message));p.on('request',r=>requests.push(r.url()))
 p.on('console',e=>{if(e.type()==='error')errors.push(e.text().slice(0,145))})
 p.setDefaultTimeout(9500)
 await p.goto(url)
 await p.evaluate(()=>document.fonts.ready)
 assert.deepEqual(errors,[])
 if(process.argv.includes('shots')&&[390,1366].includes(w))await p.screenshot({path:path.resolve('ranges/'+label+'-'+w+'.png'),fullPage:true})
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
  let selected=0,selections=0
  sweep()
  for(let section of document.querySelectorAll('details'))section.open=true
  ck(get('total').textContent===report.counts.expanded.sales+' / '+report.counts.planned,'totals')
  ck(get('window').options.length===report.through,'periods')
  for(let [idx,z] of report.windows.entries()){
   get('window').value=String(idx);get('window').dispatchEvent(new Event('change'))
   for(const btn of document.querySelectorAll('.filters button')){
     btn.click();selections++
     const mode=btn.dataset.key
     const records=z.rows.filter(x=>mode==='all'||mode===x.category)
     const buttons=[...get('paths').querySelectorAll('button')]
     ck(buttons.length===records.length,'paths')
     ck(btn.getAttribute('aria-pressed')==='true','pressed')
     sweep()
     if(!records.length)ck(get('explanation').innerText.includes('No paths'),'blank')
     for(let [j,b] of buttons.entries()){
      b.click();selected++
      const row=records[j],txt=get('explanation').innerText
      ck(b.getAttribute('aria-pressed')==='true'&&get('paths').querySelectorAll('[aria-pressed=true]').length===1,'chosen')
      ck(b.dataset.id===row.asset+'-'+row.style&&txt.includes(row.asset),'coin')
      ck(Boolean(get('explanation').querySelector('.bill'))===Boolean(row.expanded.cost),'charged')
      if(row.expanded.buy.available)ck(txt.includes((row.expanded.buy.atoms/1e6).toFixed(6)),'quantity')
      if(row.expanded.sell.available)ck(txt.includes((row.expanded.sell.atoms/1e6).toFixed(6)),'sale')
      sweep()
     }
   }
  }
  return [selections,selected,[...document.links].map(a=>a.getAttribute('href'))]
 },doc)
 assert.deepEqual(touched.slice(0,2),[4*doc.through,12*doc.through])
 for(let f of touched[2])if(!f.startsWith('https://')&&(label!=='0'||f!=='Range-kit.zip'))assert.ok(path.basename(f)===f&&fs.statSync(path.join(loc,f)).isFile())
 assert.deepEqual(errors,[]);assert.deepEqual(requests,[url])
 console.log(w,'ok',touched.slice(0,2))
 await c.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await test(b,w)}).catch(e=>{console.error(e.stack.slice(0,670));process.exitCode=1})
