const fs=require('node:fs'),path=require('node:path'),{pathToFileURL,fileURLToPath}=require('node:url'),assert=require('node:assert/strict'),crypto=require('node:crypto')
const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const [name,folder,kind]=process.argv.slice(2)
assert(/^(Panel-[a-f0-9]{12}|Creative)\.html$/.test(name)&&/^[a-zA-Z0-9]+$/.test(folder))
const dir=path.join(__dirname,folder),file=(name==='Creative.html'?path.join(__dirname,'../../../outputs/Pip-Strategies'):__dirname)+'/'+name
const hash=crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex')
assert(name==='Creative.html'||name.includes(hash.slice(0,12)))
const expected=JSON.parse(fs.readFileSync(path.join(__dirname,'../three_places/Accounts.json'),'utf8')).filter(x=>!x.excluded&&x.mode!=='Cash')
fs.mkdirSync(dir)
const checks=[],errors=[],url=pathToFileURL(file).href
withBrowser(async b=>{
 for(const width of kind==='all'?[1440,1024,881,880,681,680,390,320]:[1440,390,320]){
  const c=await b.newContext({offline:true,viewport:{width,height:width<681?844:972},deviceScaleFactor:1})
  const p=await c.newPage()
  p.on('request',r=>{if(r.url()!==url&&!r.url().startsWith('data:'))errors.push('external')})
  p.on('pageerror',e=>errors.push(e.message))
  p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,120))})
  p.setDefaultTimeout(4000)
  await p.goto(url)
  await p.waitForSelector('html[data-ready=yes]')
  for(const a of await p.evaluate(()=>Array.from(document.links,x=>x.href)))if(a.startsWith('file:'))assert(fs.existsSync(fileURLToPath(a)))
  if([1440,390,320,881].includes(width))await p.screenshot({path:path.join(dir,width+'-start.png')})
  for(const v of expected){
    const data=await p.evaluate(async v=>{
      for(const k of ['window','cost','mode'])document.querySelector('[data-'+k+'="'+v[k]+'"]').click()
      await new Promise(requestAnimationFrame)
      const t=id=>document.getElementById(id).textContent
      const n=id=>Number(t(id).replaceAll('−','-').replace('$','').replace('+',''))
      const svg=document.querySelector('#chart svg')
      return {bal:n('balance'),net:n('net'),gross:n('gain'),fees:n('costs'),sales:n('sales'),omit:n('without'),deny:Number(t('declines').split(' ')[0]),time:t('chartData'),w:document.documentElement.scrollWidth,h:svg.getBoundingClientRect().height}
    },v)
    assert(data.w<=width&&data.h>=175)
    const cash=e=>Math.round(e*1e6)
    assert.equal(data.bal,Number((v.final/1e6).toFixed(4)))
    assert.equal(cash(data.net),v.net);assert.equal(cash(data.gross),v.gross);assert.equal(cash(data.fees),-v.fees)
    assert.equal(data.sales,v.sales);assert.equal(cash(data.omit),v.without_best);assert.equal(data.deny,v.rejected)
    assert(data.time.includes((v.final/1e6).toFixed(6)))
    assert.deepEqual(errors,[])
    checks.push({width,window:v.window,mode:v.mode,cost:v.cost,...data})
  }
  await c.close()
 }
}).then(()=>{fs.writeFileSync(path.join(dir,'Report.json'),JSON.stringify({hash,checks,errors},null,2)+'\n',{flag:'wx'});console.log(hash,checks.length,errors.length)}).catch(e=>{console.error(e);process.exitCode=1})
