'use strict'
const path=require('node:path'),fs=require('node:fs'),crypto=require('node:crypto')
const assert=require('node:assert/strict')
const {withBrowser}=require('../../../../pip-next-lab/lab.cjs')
const {layout}=require('./layout.cjs')
const {scaled,rounded,numeric,checkValue,fraction,expected,group}=require('./metrics.cjs')
const sha=b=>crypto.createHash('sha256').update(b).digest('hex')
async function verify(b) {
 const ids=['challenge.cjs','layout.cjs','metrics.cjs','Scope.md']
 const out={purpose:'Fabricated, offline challenges only',code:Object.fromEntries(ids.map(id=>[id,sha(fs.readFileSync(path.join(__dirname,id)))])),checks:[]}
 const check=(name,test)=>{assert(test,name);out.checks.push(name)}
 check('half up +',rounded('1.245000000000')===125)
 check('half up −',rounded('-1.225000000000')===-123)
 check('below threshold',rounded('-0.004999999999')===0)
 check('ignore space',numeric('−3.95 pp','pp',true)===-395)
 check('positive sign required',numeric('31.00 %','pct',true)===null)
 check('USD grouping',numeric('+$41,786.00','usd',true)===4178600)
 check('USD sign',numeric('$−8.00','usd')===-800)
 check('no percent ambiguity',numeric('2.50','pct')===null&&numeric('+2.50 pp','pct')===null)
 check('match source',checkValue('+1.25%',scaled('1.245000000000'),'pct',true))
 check('wrong display',!checkValue('+1.24%',scaled('1.245000000000'),'pct',true))
 check('counts',fraction('6 / 9').join(' ')==='6 9')
 check('forced category mapping',group('XLK')==='sector'&&group('NVDA')==='company'&&group('GLD')==='other'&&group('SPY')==='index')
 const rows=['SPY','KO','NVDA','XLV','GOOGL','GLD'].map((ticker,i)=>({ticker,return_63_pct:['0.250000000000','1','0.250000000001','0','1','-2'][i],above_sma_200:i===3}))
 const preset={instruments:rows}
 const exp=expected(preset,63,'all')
 check('reference pinned and alphabetical tie',exp.names.join(' ')==='SPY GOOGL KO NVDA XLV GLD')
 check('precision exceeds displayed rounding',exp.beats===3&&exp.positive===3)
 check('filter does not move aggregate',expected(preset,63,'sector').positive===3)
 check('wrong digest differs',sha('version1')!==sha('version2'))
 const c=await b.newContext({viewport:{width:320,height:720},offline:true,serviceWorkers:'block'})
 const p=await c.newPage()
 await c.route('**/*',route=>route.abort())
 const examples=[
  ['baseline','',null],
  ['overflow','<div style="width:600px">Panel</div>','horizontal overflow'],
  ['clip','<div style="width:16px;overflow:hidden;white-space:nowrap">Hidden price comparison</div>','width clips text'],
  ['clip height','<div style="height:4px;overflow:hidden">Short</div>','height clips text'],
  ['duplicate','<i id="a">New</i>','duplicate id'],
  ['invisible','<button style="opacity:0">Hide</button>','invisible control'],
  ['outside viewport','<span style="position:absolute;left:-10px">Example</span>','text outside'],
  ['button','<button style="height:5px;width:5px">Go</button>','small control'],
 ]
 for(const [label,fragment,reason] of examples){
  await p.setContent('<!doctype html><html lang="en"><meta charset="utf-8"><title>Invented page</title><body><h1 id="a">Test</h1>'+fragment+'</body></html>')
  const r=await p.evaluate(layout,{fixture:true})
  check(label,reason?r.issues.some(x=>x.includes(reason)):r.issues.length===0)
 }
 await c.close()
 const buf=JSON.stringify(out,null,2)+'\n'
 const target=path.join(__dirname,'Challenge.json')
 if(!fs.existsSync(target))fs.writeFileSync(target,buf,{flag:'wx'})
 assert.equal(fs.readFileSync(target,'utf8'),buf)
 console.log('challenge',out.checks.length,sha(buf))
}
withBrowser(verify).catch(e=>{console.error(String(e.message).slice(0,180));process.exitCode=1})
