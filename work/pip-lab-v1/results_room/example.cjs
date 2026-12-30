'use strict'
const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const fs=require("node:fs"),path=require("node:path"),hash=require('node:crypto'),assert=require("node:assert/strict")
const {pathToFileURL}=require("node:url")
const base=path.resolve(__dirname,"../../../outputs/Pip-Strategies")
const file=path.join(base,'Dashboard.html'),uri=pathToFileURL(file).href
const original=JSON.parse(fs.readFileSync(path.resolve(__dirname,"../teams/dashboard_review/PreviewCheck02.json"),'utf-8'))
const digest=hash.createHash('sha256').update(fs.readFileSync(file)).digest('hex')
assert.equal(original.sha256,digest)
const dir=path.join(__dirname,process.argv[2])
assert(/^[a-zA-Z0-9]+$/.test(process.argv[2]))
fs.mkdirSync(dir)
const checks=[],errors=[]
withBrowser(async b=>{
 for(const width of [1440,390,320,768]){
   const c=await b.newContext({offline:true,timezoneId:'UTC',deviceScaleFactor:1,viewport:{width,height:width<=390?844:960}})
   const p=await c.newPage()
   p.on('pageerror',e=>errors.push(e.message));p.on('request',r=>{if(r.url()!==uri&&!r.url().startsWith('data:'))errors.push('Unexpected read')})
   p.setDefaultTimeout(4500)
   await p.goto(uri)
   await p.evaluate(()=>document.fonts.ready)
   const ref=original.profiles.find(x=>x.width===width)
   for(const opt of Object.keys(ref.states)){
     await p.selectOption('#previewChoice',opt)
     await p.evaluate(()=>window.scrollTo(0,0))
     const state=await p.evaluate(()=>{
        const t=id=>document.getElementById(id).innerText
        return {banner:document.querySelector('.previewBar').innerText,dimensions:[document.documentElement.scrollWidth,innerWidth,document.documentElement.clientWidth],layout:document.documentElement.scrollWidth<=innerWidth,
           vote:t('reviewVote'),gate:t('reviewGate'),order:t('reviewOrder'),money:t('balance'),realized:t('resultRealized'),marked:t('resultUnrealized'),positions:t('positions')}
     })
     assert(state.layout&&state.banner.includes('example data · swaps unavailable'),JSON.stringify(state))
     for(const id of ['vote','gate','order','money','realized','marked','positions'])assert.equal(state[id],ref.states[opt][id])
     checks.push({width,opt,...state})
     if((width===390||width===1440)&&opt==='refused')await p.screenshot({path:path.join(dir,width+'-demo.png')})
     assert.deepEqual(errors,[])
   }
   await c.close()
 }
}).then(()=>{fs.writeFileSync(path.join(dir,'Report.json'),JSON.stringify({digest,checks,errors},null,2)+'\n',{flag:'wx'});console.log(digest,checks.length,errors.length)}).catch(e=>{console.error(e);process.exitCode=1})
