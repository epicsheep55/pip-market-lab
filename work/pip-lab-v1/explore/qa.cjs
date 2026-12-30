"use strict"
const {path,local,withBrowser,links,assert,fs,digest,measures}=require('../teams/profit_review/browser.cjs')
const {pathToFileURL}=require('node:url')
const root=path.resolve(__dirname,'../../..')
function pageOf(dir,name,pin,installed=false){
 assert.match(pin,/^[a-f0-9]{64}$/)
 assert.match(name,/^[A-Za-z]+$/)
 const p=installed?path.resolve(root,'outputs','Pip-Strategies',name+'.html'):path.resolve(dir,'Draft-'+pin.slice(0,12)+'.html')
 assert.equal(digest(p),pin)
 assert.equal(fs.realpathSync(p).toLowerCase(),p.toLowerCase())
 const s=fs.readFileSync(p,'utf8')
 assert(!/<(iframe|object|embed|form|base|video|audio)\b/i.test(s)&&!/<script[^>]*\bsrc\s*=/i.test(s))
 assert(s.includes("default-src 'none'")&&s.includes('Content-Security-Policy'))
 return {p,href:pathToFileURL(p).href,pin}
}
async function view(p,test,w,label=''){
 const out=path.resolve(path.dirname(test.p),'Screen-'+test.pin.slice(0,10)+'-'+w+label+'.png')
 if(!fs.existsSync(out))await p.screenshot({path:out})
}
module.exports={path,local,withBrowser,links,assert,fs,digest,measures,pageOf,view}
