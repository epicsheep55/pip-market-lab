"use strict"
const {path,local,withBrowser,links,assert,fs,digest,measures,pageOf,view}=require('../explore/qa.cjs')
const [pin,installed]=process.argv.slice(2)
const t=pageOf(__dirname,'Brief',pin,installed==='installed')
withBrowser(async browser=>{
for(const w of [1300,390,320,370,410,480,605,650,750,849,860,985,1080]){
 await local(browser,t,w,w===1300?1020:890,async p=>{
  async function shape(){
   const v=await measures(p)
   if(v.issues.length)console.log(w,v.issues.slice(0,3))
   assert.equal(v.issues.length,0)
   const defects=await p.evaluate(()=>{
    const out=[]
    for(const el of [...document.querySelectorAll('select')].filter(v=>v.offsetWidth>0)){
     const ctx=document.createElement('canvas').getContext('2d')
     const css=getComputedStyle(el)
     ctx.font=css.fontWeight+' '+css.fontSize+' '+css.fontFamily
     const width=Math.ceil(ctx.measureText(el.selectedOptions[0].textContent).width)
     if(width+parseFloat(css.paddingLeft)+20>el.clientWidth)out.push([el.id,width,el.clientWidth])
    }
    return out
   })
   assert.deepEqual(defects,[],"option overflow "+w+JSON.stringify(defects))
  }
  const l=await links(p,t)
  const txt=async (s,z)=>assert.equal(await p.innerText('#'+s),z)
  const select=async (s,z)=>p.selectOption('#'+s,z)
  const btn=async s=>p.click('#'+s)
  const screen=async (label='')=>{if(!installed&&[1300,390].includes(w)){await p.evaluate(()=>window.scrollTo(0,0));await view(p,t,w,label)}}
  await shape()
  await txt('amount','$49,170')
  await txt('nc','0 / 115')
  assert((await p.innerText('#selected')).includes('$49,170.'))
  await p.focus('#cursor');await p.keyboard.press('Home')
  assert((await p.innerText('#selected')).includes("Jan 2016 – Dec 2016 · $61,017.63"))
  await p.keyboard.press('End');assert((await p.innerText('#selected')).includes('Jul 2025 – Jun 2026'))
  await p.locator('#chart').click({position:{x:1,y:70}})
  await screen()
  await select('stock','original');await select('span','16')
  await txt('nc','1 / 111')
  await select('span','126'); await txt('amount','$1,119,402');await shape()
  await select('stock','screen');await txt('amount','$426,632')
  await select('cost','stress');await txt('amount','$419,874')
  await select('stock','qqq');await txt('amount','$288,740')
  await select('stock','cash');await txt('amount','$40,000')
  await p.focus('#spend');await p.keyboard.press('Enter')
  await txt('amount','19 of 60')
  assert(!await p.isVisible('#inspect'))
  assert((await p.innerText('#counter')).includes('$33,390'))
  assert.equal(await p.locator('#chart .paid').count(),19)
  await screen('-bills')
  await select('fund','MTUM');await txt('amount','16–17 of 60')
  await select('fundcost','stress');await txt('amount','16 of 60')
  await select('fund','IVV');await txt('amount','16 of 60')
  await select('delay','10');await txt('amount','6 of 6');await shape()
  await select('fund','SPMO');await select('fundcost','base');await txt('nc','$240,199')
  await btn('earn');await txt('amount','−$2,600');await screen('-work')
  assert((await p.innerText('#selected')).includes('−$27.00'))
  await btn('high');await txt('amount','$49,340')
  await btn('loss');await txt('amount','$39,540')
  await select('condition','joint');await txt('amount','$2,900')
  await select('condition','slow');await txt('nc','87 h')
  await select('condition','no_inquiries');await txt('amount','−$5,300')
  await select('condition','idle');await txt('amount','$0')
  await p.click('.footnotes details summary');await shape()
  for(const [id,n]of [['hold',3],['stop',3],['test',3],['all',9]]){
    await btn(id);assert.equal(await p.locator('.idea:visible').count(),n)
  }
  await p.locator('.idea details summary').first().click()
  await shape()
  if(!installed&&[1300,390].includes(w)){
    await p.locator('#ideas').evaluate(x=>x.scrollIntoView())
    await view(p,t,w,'-ideas')
  }
  console.log(w,l.length)
 })
}
}).catch(e=>{console.error(e.stack);process.exitCode=1})
