// Compare the natural width of every option with the closed control.
const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const {pathToFileURL}=require('node:url'),{createHash}=require('node:crypto')
const [pin,phase]=process.argv.slice(2)
assert(/^[0-9a-f]{64}$/.test(pin)&&['stage','live'].includes(phase))
const proof=path.join(__dirname,'proof-'+pin.slice(0,12))
const page=path.join(phase==='stage'?proof:path.resolve(__dirname,'../../../outputs/Pip-Day'),'Start.html')
assert.equal(createHash('sha256').update(fs.readFileSync(page)).digest('hex'),pin)
const widths=[1440,1248,1144,1050,1049,920,811,810,670,581,580,482,425,391,390,375,351,350,320,280]
withBrowser(async b=>{
 const ctx=await b.newContext({deviceScaleFactor:1,offline:true})
 const p=await ctx.newPage(),url=pathToFileURL(page).href,requests=[]
 p.on('request',r=>requests.push(r.url()))
 await p.route(/^https?:/,r=>r.abort())
 await p.goto(url)
 await p.evaluate(()=>document.fonts.ready)
 const report={pin,phase,widths,controls:0,choices:0,overflow:[],network:0}
 for(const w of widths){
  await p.setViewportSize({width:w,height:930})
  const tests=await p.evaluate(()=>{
   const result=[]
   for(const id of ['lots','sizes','costs']){
    document.getElementById('go-'+id).click()
    for(const s of document.querySelectorAll('#'+id+' select')){
     const style=getComputedStyle(s)
     const available=s.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight)-20
     const span=document.createElement('span')
     span.style.cssText='position:absolute;visibility:hidden;white-space:nowrap'
     for(const prop of ['fontFamily','fontSize','fontWeight','letterSpacing','fontVariantNumeric'])
      span.style[prop]=style[prop]
     document.body.append(span)
     const options=[]
     for(const op of s.options){
      span.textContent=op.label
      options.push({name:op.label,extra:Math.ceil(span.getBoundingClientRect().width-available)})
     }
     span.remove()
     result.push({id:s.id,options})
    }
   }
   return result
  })
  assert.equal(tests.length,11)
  report.controls+=tests.length
  for(const t of tests){
   report.choices+=t.options.length
   for(const o of t.options)if(o.extra>0)report.overflow.push({width:w,id:t.id,...o})
  }
 }
 assert.deepEqual(requests,[url])
 await ctx.close()
 const out=path.join(proof,'options-'+phase+'.json'),body=JSON.stringify(report,null,2)+'\n'
 if(!fs.existsSync(out))fs.writeFileSync(out,body,{flag:'wx'})
 assert.equal(fs.readFileSync(out,'utf8'),body)
 console.log(JSON.stringify(report))
 if(report.overflow.length)process.exitCode=1
}).catch(e=>{console.error(e.message);process.exitCode=1})
