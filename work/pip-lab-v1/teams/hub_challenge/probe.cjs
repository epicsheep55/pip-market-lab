const {withBrowser,local,links,target,measures,keyboard}=require('../profit_review/browser.cjs')
const test=target('work/pip-lab-v1/explore/Draft-1268dc89e917.html','1268dc89e91718ffa63bcbe8a84da76b520d6eecb9b27fe8cef5ac2b212dd68a')
withBrowser(async b=>{for(const w of [320,354,375,390,640,800,801,1024,1440]){
 await local(b,test,w,610,async p=>{
 const frames=[]
 await p.locator('.notes summary').click()
 const linksHere=await links(p,test)
 for(const name of ['compare','target','markets','scans','creative']){
 await p.locator('#pages a[href="#'+name+'"]').click()
 const dims=await measures(p)
 const wraps=await p.evaluate(()=>[...document.querySelectorAll('td,b,th,dd,.num,.huge')].filter(e=>e.offsetWidth&&/\$|%/.test(e.innerText)&&!e.innerText.includes(' ')).filter(e=>{let r=document.createRange();r.selectNodeContents(e);return r.getClientRects().length>1}).map(e=>e.innerText))
 const focus=w===320||w===1440?(await keyboard(p)).filter(x=>!x.centered||!x.visible||!x.outline||!x.focusVisible):null
 frames.push([name,dims.issues,wraps,focus])
 }
 console.log(w,linksHere.length,JSON.stringify(frames))
 })
}}).catch(console.error)
