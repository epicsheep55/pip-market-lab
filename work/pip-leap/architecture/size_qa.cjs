const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict'),{pathToFileURL}=require('node:url')
const mode=process.argv[2],published=process.argv.includes('published')
assert.ok(['First','Both','Fixture'].includes(mode))
assert.ok(mode!=='Fixture'||!published)
const loc=published?path.resolve('../../../outputs/Pip-Leap/Sizing',mode):path.resolve('ticket',mode)
const doc=JSON.parse(fs.readFileSync(path.join(loc,'Size.json'),'utf8'))
const target=pathToFileURL(path.join(loc,'Size.html')).href
async function test(b,w){
 const c=await b.newContext({viewport:{width:w,height:w<600?865:1100},offline:true,locale:'en-US',serviceWorkers:'block'})
 const p=await c.newPage(),errs=[],seen=[]
 p.on('request',r=>seen.push(r.url()))
 p.on('pageerror',e=>errs.push(e.message))
 p.on('console',e=>{if(e.type()==='error')errs.push(e.text().slice(0,130))})
 p.setDefaultTimeout(9000)
 await p.goto(target)
 await p.evaluate(()=>document.fonts.ready)
 assert.deepEqual(errs,[])
 assert.deepEqual(await p.evaluate(()=>JSON.parse(document.getElementById('data').textContent)),doc)
 if(process.argv.includes('shots')&&[1366,390].includes(w))await p.screenshot({path:path.resolve('ticket/'+mode+'-'+w+'.png'),fullPage:true})
 const result=await p.evaluate(data=>{
   const get=k=>document.getElementById(k),check=(c,m)=>{if(!c)throw Error(m)}
   const choose=(k,v,dispatch=false)=>{get(k).value=String(v);if(dispatch)get(k).dispatchEvent(new Event('change'))}
   const usd=v=>'$'+(v/1e6).toFixed(6)
   const sizes=()=>{check(document.documentElement.scrollWidth<=innerWidth+1,'page width '+innerWidth)
    check(!/undefined|NaN|Infinity|\bnull\b/.test(document.body.innerText),'bad number')
    for(const el of document.querySelectorAll('header,.panel,.brand,.fields,dl,dd,dt,label,.badge,.pair,.group,#steps,.costs,.costs div,details,summary,select,h1,h2,h3,p,code')){
      check(!el.clientWidth||el.scrollWidth<=el.clientWidth+2,el.tagName+' '+el.className+' '+el.textContent.slice(0,45))
    }}
   sizes()
   for(const det of document.querySelectorAll('details'))det.open=true
   sizes()
   let num=0
   for(const group of ['aligned','all']){
    choose('which',group,true)
    const g=data.sets[group]
    check(get('pairs').children.length===Object.keys(g.pairs).length,'pairs')
    for(const item of data.profiles.grid){
     choose('program',item.token);choose('size',item.plan);choose('mark',item.mark,true)
     const tallies=Array.from(get('costs').querySelectorAll('b'),b=>Number(b.textContent.replaceAll(',','')))
     check(tallies[0]===g.flags.checked&&tallies[1]===g.reference[item.mark].cost_check&&tallies[3]===g.reference[item.mark]['0'],'price figures')
     if(item.blocked){check(get('value').textContent==='No room'&&get('bar').hidden&&!get('breakdown').children.length,'blocked');num++}
     for(const m of item.models){
      choose('created',m.creates,true)
      check(get('value').textContent===usd(item.principal),'principal')
      check(get('breakdown').children.length===4&&get('bar').children.length===4,'labels')
      check(get('steps').textContent.includes(usd(m.min_p_at_cap)),'cutoff')
      check(get('steps').textContent.includes(usd(item.min_back_at_cap)),'sale floor')
      check(get('status').querySelector('h3').textContent===({'blocked':'Fails the 15% stop test','fee-sensitive':'Depends on the actual charge','needs price':'Needs fresh prices','debit':'Opening balance too small'})[m.status],'status')
      num++
     }
     if(item.mark==='40'||item.mark==='61.29'||item.mark==='200')sizes()
    }
   }
   return {num,links:[...document.links].map(a=>a.getAttribute('href'))}
 },doc)
 assert.equal(result.num,156)
 for(const fn of result.links)if(!fn.startsWith('https://solana.com/'))assert.ok(path.basename(fn)===fn&&fs.statSync(path.join(loc,fn)).isFile())
 assert.deepEqual(errs,[])
 assert.deepEqual(seen,[target])
 console.log(w,result.num,'ok')
 await c.close()
}
withBrowser(async b=>{for(const w of [1366,390,1000,760,560,320])await test(b,w)}).catch(e=>{console.error(e.stack.slice(0,780));process.exitCode=1})
