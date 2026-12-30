// Offline comparison of the two retained renders and all local link destinations.
'use strict'
const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict')
const {pathToFileURL,fileURLToPath}=require('node:url')
const hash=f=>require('node:crypto').createHash('sha256').update(fs.readFileSync(f)).digest('hex')
const local=(...p)=>path.resolve(__dirname,...p)
const read=p=>JSON.parse(fs.readFileSync(p))
const id='b7faa0ab6250'
const candidate=local('Lab-'+id+'.html')
const released=local('../../../outputs/Pip-Strategies/Decisions.html')
const a=read(local('Last/Layout.json')), b=read(local('Published/Layout.json'))
assert.equal(a.digest,hash(candidate))
assert.equal(a.digest,read(local('Inputs-'+id+'.json')).page)
assert.equal(b.digest,hash(released))
assert.equal(b.digest,'4d224c3ad1b68e9f93d181bc4a40f58ae881dc601d66f757b7ffd99d83389a34')
assert.deepEqual(a.errors,[])
assert.deepEqual(b.errors,[])
assert.deepEqual(a.checks,b.checks)
assert.equal(b.checks.length,200)
assert.equal(new Set(b.checks.map(x=>x.w+'-'+x.key)).size,200)
assert(b.checks.every(x=>x.links===31&&x.width===x.w&&!x.issues.length))
const result={preview:a.digest,release:b.digest,bytes:fs.statSync(released).size,verifiedLayouts:b.checks.length,
  checker:hash(__filename),widths:[...new Set(b.checks.map(x=>x.w))],links:[],images:{},pixelDifferences:{}}
const target=pathToFileURL(released).href
const bees=new URL('./Start.html#bees',target)
const allowed=[target,bees.href.split('#')[0]]
withBrowser(async browser=>{
  const context=await browser.newContext({offline:true,serviceWorkers:'block',viewport:{width:1440,height:950}})
  const errors=[]
  await context.route('**/*',route=>{
    const r=route.request()
    if(r.method()==='GET'&&allowed.includes(r.url().split('#')[0]))return route.continue()
    errors.push('unapproved request')
    return route.abort()
  })
  const p=await context.newPage()
  p.on('pageerror',e=>errors.push(e.message))
  p.on('console',m=>{if(m.type()==='error')errors.push(m.text())})
  await p.goto(target)
  const links=await p.evaluate(()=>[...document.links].map(a=>({ref:a.getAttribute('href'),url:a.href})))
  assert.equal(links.length,31)
  for(const {ref,url} of links){
    const u=new URL(url)
    assert.equal(u.protocol,'file:')
    assert(fs.statSync(fileURLToPath(u)).isFile())
    if(u.hash&&url!==bees.href){
      assert.equal(u.href.split('#')[0],target)
      assert(await p.evaluate(h=>!!document.getElementById(h),u.hash.slice(1)))
    }
    result.links.push(ref)
  }
  assert.equal(links.filter(x=>x.url===bees.href).length,1)
  await p.locator('a[href$="Start.html#bees"]').click()
  await p.waitForURL(bees.href)
  await p.locator('#peakBoard').waitFor({state:'visible'})
  assert.equal(await p.locator('#cases [data-case=bees]').getAttribute('aria-pressed'),'true')
  result.originalBeesLink=true
  await p.goto('about:blank')
  const names=dir=>fs.readdirSync(local(dir)).filter(name=>name.endsWith('.png')).sort()
  const captures=names('Published')
  assert.deepEqual(captures,names('Last'))
  assert.equal(captures.length,40)
  for(const name of captures){
    const old=local('Last',name), current=local('Published',name)
    result.images[name]=hash(current)
    if(hash(old)===result.images[name])continue
    const diff=await p.evaluate(async sources=>{
      const images=await Promise.all(sources.map(async src=>{
        const im=new Image()
        im.src=src
        await im.decode()
        const c=document.createElement('canvas')
        c.width=im.width
        c.height=im.height
        const ctx=c.getContext('2d')
        ctx.drawImage(im,0,0)
        return ctx.getImageData(0,0,c.width,c.height)
      }))
      const [a,b]=images
      if(a.width!==b.width||a.height!==b.height)throw Error('dimensions changed')
      let changed=0,x0=a.width,y0=a.height,x1=0,y1=0
      for(let i=0;i<a.data.length;i+=4){
        if(a.data[i]===b.data[i]&&a.data[i+1]===b.data[i+1]&&a.data[i+2]===b.data[i+2]&&a.data[i+3]===b.data[i+3])continue
        const x=(i/4)%a.width,y=Math.floor(i/4/a.width)
        x0=Math.min(x0,x);y0=Math.min(y0,y);x1=Math.max(x1,x);y1=Math.max(y1,y)
        changed++
      }
      return {width:a.width,height:a.height,changed,bounds:changed?[x0,y0,x1,y1]:null}
    },[old,current].map(f=>'data:image/png;base64,'+fs.readFileSync(f).toString('base64')))
    result.pixelDifferences[name]=diff
  }
  assert.deepEqual(errors,[])
  await context.close()
  const out=local('Published/Verification.json'),data=JSON.stringify(result,null,2)+'\n'
  if(fs.existsSync(out))assert.equal(fs.readFileSync(out,'utf8'),data)
  else fs.writeFileSync(out,data,{flag:'wx'})
  console.log(result.release,result.verifiedLayouts,result.links.length,result.originalBeesLink,result.pixelDifferences)
}).catch(e=>{console.error(e);process.exitCode=1})
