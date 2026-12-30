const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const {pathToFileURL}=require('node:url'),path=require('path')
const k=process.argv[2]
if(!/^n\d+-r\d+-r\d+-\d+$/.test(k))throw Error('preview')
withBrowser(async b=>{for(const w of [1366,390]){
 const c=await b.newContext({viewport:{width:w,height:1150},offline:true,serviceWorkers:'block'})
 const p=await c.newPage()
 await p.goto(pathToFileURL(path.resolve('desk/copies/'+k+'.html')).href)
 await p.evaluate(()=>document.fonts.ready)
 await p.locator('#review').screenshot({path:'desk/safety'+w+'.png'})
 console.log(w,await p.evaluate(()=>[...document.querySelectorAll('#review *')].filter(v=>v.clientWidth&&v.scrollWidth-v.clientWidth>1).map(v=>[v.tagName,v.className,v.id,v.clientWidth,v.scrollWidth,getComputedStyle(v).display])))
 await c.close()
}}).catch(e=>{console.log(String(e.stack).slice(0,300));process.exitCode=1})
