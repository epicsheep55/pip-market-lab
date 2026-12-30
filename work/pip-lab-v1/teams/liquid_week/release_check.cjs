'use strict'
const fs = require('node:fs'), path=require('node:path'),crypto=require('node:crypto')
const {withBrowser}=require('../../../pip-next-lab/lab.cjs')
const digest=v=>crypto.createHash('sha256').update(v).digest('hex')
const mode=process.argv[2]
if(!['save','check'].includes(mode))throw new Error('save or check')
const name=path.join(__dirname,'SaleMonth.svg'), bytes=fs.readFileSync(name)
if(digest(bytes)!=='4238a65adca4fcc6b850b64f8c33a992bbbd6be19df51ccfa7a713d1fc5e300e')throw new Error('svg changed')
function emit(file,b){
  const p=path.join(__dirname,file)
  if(mode==='save')fs.writeFileSync(p,b,{flag:'wx'})
  if(digest(fs.readFileSync(p))!==digest(b))throw new Error('pixel mismatch '+file)
  return digest(b)
}
withBrowser(async b=>{
 const c=await b.newContext({offline:true,viewport:{width:1216,height:858},deviceScaleFactor:1,serviceWorkers:'block'})
 const p=await c.newPage()
 let sent=0
 p.on('request',()=>sent++)
 await p.setContent('<html><head><meta charset="utf-8"><style>body{margin:0}</style></head><body>'+bytes.toString()+'</body></html>')
 await p.evaluate(()=>document.fonts.ready)
 const report=await p.evaluate(()=>{
   const boxes=[...document.querySelectorAll('text')].map(t=>({...t.getBoundingClientRect().toJSON(),text:t.textContent}))
   const collisions=[]
   for(const a of boxes){
    if(a.left<0||a.top<0||a.right>1216||a.bottom>858)collisions.push([a.text,'edge'])
    for (const d of boxes)if(d!==a&&d.left<a.right&&a.left<d.right&&d.top<a.bottom&&a.top<d.bottom) collisions.push([a.text,d.text])
   }
   return {labels:boxes.length,collisions}
 })
 if(sent||report.collisions.length)throw Error(JSON.stringify(report))
 const image=await p.screenshot({type:'png'})
 report.svg=digest(bytes); report.png=emit('SaleMonth.png',image); report.requests=sent
 emit('ChartProof.json',Buffer.from(JSON.stringify(report,null,2)+'\n'))
 console.log(report)
 await c.close()
}).catch(e=>{console.error(e);process.exitCode=1})
