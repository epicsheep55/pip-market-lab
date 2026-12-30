const fs=require('node:fs'), path=require('node:path'), crypto=require('node:crypto'), assert=require('node:assert/strict')
const {PNG}=require('../../pip-night-qa/node_modules/playwright-core/lib/utilsBundle.js')
const dir=__dirname
const [prefix,test]=process.argv.slice(2)
assert(/^[0-9a-f]{12}$/.test(prefix)&&['normal','rest','finished'].includes(test))
const root=prefix+'-'+(test==='normal'?'':test+'-')+'stage-'
const files=fs.readdirSync(dir).filter(fn=>fn.startsWith(root)&&fn.endsWith('.png')).sort()
assert.equal(files.length,10)
const data=[]
for (const f of files){
 const [left,right]=[f,f.replace('-stage-','-live-')].map(n=>fs.readFileSync(path.join(dir,n)))
 const a=PNG.sync.read(left), b=PNG.sync.read(right)
 assert(a.height==b.height&&a.width===b.width)
 let x0=a.width,y0=a.height,x1=-1,y1=-1,n=0,delta=0
 for(let p=0;p<a.data.length;p+=4){
  if(a.data.readUInt32LE(p)===b.data.readUInt32LE(p))continue
  let x=(p/4)%a.width,y=Math.floor(p/4/a.width)
  n++;x0=Math.min(x0,x);y0=Math.min(y0,y);x1=Math.max(x1,x);y1=Math.max(y1,y)
  for(let u=0;u<4;u++)delta=Math.max(delta,Math.abs(a.data[p+u]-b.data[p+u]))
 }
 const hashes=[left,right].map(v=>crypto.createHash('sha256').update(v).digest('hex'))
 data.push({f,hashes,pixels:n,delta,box:n?[x0,y0,x1,y1]:null})
 console.log(f.slice(root.length),n,delta,...data.at(-1).box||[])
}
const dest=path.join(dir,prefix+'-'+test+'-comparison.json')
const json=JSON.stringify(data,null,2)+'\n'
if(fs.existsSync(dest))assert.equal(fs.readFileSync(dest,'utf8'),json)
else fs.writeFileSync(dest,json,{flag:'wx'})
