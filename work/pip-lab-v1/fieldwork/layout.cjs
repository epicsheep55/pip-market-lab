"use strict"
const {path,local,withBrowser,assert,fs,digest,measures,pageOf,view}=require('../explore/qa.cjs')
const {fileURLToPath}=require('node:url')
const [pin,installed,scope]=process.argv.slice(2)
const root=path.resolve(__dirname,'../../..')
const test=pageOf(__dirname,'Fieldwork',pin,installed==='installed')
const toy=fs.readFileSync(test.p,'utf8').includes('SYNTHETIC FIXTURES ONLY')
assert.equal(toy,installed==='fixture')
const widths=toy?[1300,390,320,610,800,915]:[1300,390,320,366,420,610,730,755,810,846,885,930,981,1100]
withBrowser(async browser=>{
for(const w of widths){
 await local(browser,test,w,w===1300?1050:890,async p=>{
  const source=await p.evaluate(()=>[...document.links].map(a=>({name:a.textContent.trim(),href:a.href})))
  const ext=source.filter(x=>!x.href.startsWith("file:"))
  assert.deepEqual(ext,[{name:"Data provided by CoinLore",href:"https://www.coinlore.com/"}])
  for(const x of source.filter(x=>x.href.startsWith("file:"))){
    const u=new URL(x.href),f=fileURLToPath(u)
    assert(x.name&&!u.hostname&&!u.search&&f.startsWith(root+path.sep)&&fs.statSync(f).isFile()&&fs.realpathSync(f).toLowerCase()===f.toLowerCase())
    if(u.hash)assert(await p.evaluate(k=>!!document.getElementById(k),u.hash.slice(1)))
  }
  const check=async()=>{
    const x=await measures(p)
    assert.deepEqual(x.issues,[],w+JSON.stringify(x.issues))
    assert(!/NaN|undefined|\bnull\b|Infinity/.test(await p.innerText("main")),"unresolved value")
    assert(await p.locator('.head a').isVisible())
  }
  const pic=async label=>{if((installed!=='installed')&&[1300,390].includes(w)&&(!toy||scope==='partial')){
      await p.evaluate(()=>window.scrollTo(0,0));await view(p,test,w,label)}}
  await check()
  assert.equal(await p.locator("#holdNames>div").count(),4)
  await pic("")
  await p.focus("#at");await p.keyboard.press("Home")
  assert.equal(await p.inputValue("#at"),"0")
  await p.keyboard.press("End")
  assert.equal(await p.inputValue("#at"),"19")
  await p.selectOption("#period","3s")
  assert.equal(await p.locator('.interval').count(),6)
  await p.selectOption("#branch","expected.minimum")
  await p.selectOption("#fee","failure")
  await p.selectOption("#clock","2")
  assert((await p.innerText('#meta')).includes('$0.875971'))
  await check()
  await p.click("#reset")
  await p.focus("#wide");await p.keyboard.press("Enter")
  assert.equal(await p.locator('.interval').count(),11)
  assert.equal(await p.locator('#clock option').count(),12)
  assert(!await p.locator("#holdCard").isVisible())
  await pic("-catalog");await check()
  await p.selectOption("#bps","20");await p.selectOption("#alt","liquid")
  await p.selectOption("#clock","11")
  await check()
  if((installed!=='installed')&&[390,1300].includes(w)&&(!toy||scope==='partial')){
    await p.locator('#record').evaluate(el=>el.scrollIntoView())
    await view(p,test,w,'-checks')
  }
  if([390,1300].includes(w)){
   const errors=await p.evaluate(()=>{
    const errs=[]
    const id=n=>document.getElementById(n),text=n=>id(n).textContent
    for (const amount of [1/3,1,4,5,6,30,3100,4999,5000,5001,20000,1250000000]){
      for(const v of [amount,-amount]){
        for(const [text,scale,err] of [[pennies(v),1e4,.00050001],[dollars(v),1e6,.00500001]]){
          const n=Number(text.replace(/[+$¢,]/g,"").replace("−","-"))
          if(Math.sign(v)!==Math.sign(n)||Math.abs(n-v/scale)>err)errs.push("tiny amount "+v+" "+text)
        }
      }
    }
    const data=JSON.parse(document.querySelector("script").textContent.split("const dataset=")[1].split(";\n")[0])
    for(const [k,c] of Object.entries(data.route.branches)){
      const [h,u,t,charge,s]=k.split(".")
      id("period").value=h+(s?"s":"");id("branch").value=u+"."+t;id("fee").value=charge
      id("mini").click()
      const matched=c.points.filter(x=>x.peer!==null)
      const measured=matched.reduce((a,b)=>a+b.value,0)
      const shown=text("headline")
      const result=Number(shown.replace("−","-").replace(/[+,¢]/g,""))
      if(matched.length===0?shown!=="Unknown":!Number.isFinite(result)||Math.sign(measured)!==Math.sign(result)||Math.abs(result-measured/10000)>.00050001)errs.push(k)
      if(id("tiles").children.length!==c.n||id("tiles").querySelectorAll(".absent").length!==c.n-matched.length)errs.push(k+" dates")
      if(c.path?.ending==null && text("challenge").includes("would end"))errs.push(k+" gap")
      if(c.overlap && !text("challenge").includes("overlaps"))errs.push(k+" overlap")
      if(matched.length<c.n && text("status")!=="Incomplete")errs.push(k+" state")
      if(!text("challenge")||!text("focus"))errs.push(k+" empty")
    }
    for(const ctrl of ["core","liquid"])for(const b of ["20","50"]){
     id("alt").value=ctrl;id("bps").value=b;id("wide").click()
     const ref=data.catalog.screens[ctrl]
     const v=ref.diff[b].amount
     if(id("tiles").querySelectorAll(".absent").length!==11-ref.count)errs.push(ctrl+b+" gaps")
     if((v===null)!==(text("headline")==="Unknown"))errs.push(ctrl+b+" unavailable")
     if(v!==null&&Math.abs(Number(text("headline").replace(/[$,+]/g,"").replace("−","-"))-v/1e6)>.005001)errs.push(ctrl+b+" dollars")
     if((data.carry["broad_"+b].carry.net===null)!==id("aList").children[1].textContent.includes("Unknown"))errs.push("unfunded result")
    }
    return errs
   })
   assert.deepEqual(errors,[])
  }
  console.log(w,source.length)
 })
}
}).catch(e=>{console.error(e.stack);process.exitCode=1})
