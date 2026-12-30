"use strict"
const {local,withBrowser,links,assert,measures,pageOf,view}=require('../explore/qa.cjs')
const [pin,state]=process.argv.slice(2)
const test=pageOf(__dirname,'Status',pin,state==='installed')
const cases=[
 ['standard','available',41,'June 2024','$3,550','$729,107','$2,737.46','47,335','116,665'],
 ['higher','available',40,'May 2024','$2,816','$707,554','$2,676.93','44,391','115,609'],
 ['higher','surplus',39,'June 2023','$69,792','$707,554','$2,676.93','107,368','48,632'],
 ['standard','surplus',40,'July 2023','$69,921','$729,107','$2,737.46','109,706','50,294']]
const widths=[1300,390,320,340,365,425,550,705,730,855,901,955,1024,1152]
withBrowser(async browser=>{
 for(const w of widths){
  await local(browser,test,w,w===1300?1050:896,async p=>{
   const refs=await links(p,test)
   assert.equal(refs.length,13)
   const m=async()=>{
    const chk=await measures(p)
    assert.deepEqual(chk.issues,[],String(w)+' '+JSON.stringify(chk.issues))
    assert(!/NaN|Infinity|undefined|@@/.test(await p.innerText('body')))
   }
   await m()
   if(!state&&[1300,390,320,901].includes(w))await view(p,test,w)
   await p.focus('#year')
   await p.keyboard.press('Home')
   assert.equal(await p.textContent('#chosen'),'2016')
   assert.equal(await p.textContent('#selected'),'$41,715')
   for(const [cost,policy,n,miss,end,finish,cap,g,u] of cases){
    await p.selectOption('#cost',cost)
    await p.locator('#'+policy).click()
    const got=await p.evaluate(()=>{
     const txt=id=>document.getElementById(id).textContent
     return [txt('bills'),txt('miss'),txt('remaining'),txt('finish'),txt('limit'),txt('source'),document.querySelectorAll('.yes').length,document.querySelectorAll('.no').length]
    })
    assert.deepEqual(got.slice(0,5),[n+' of 60 paid','First miss in '+miss,end,finish,cap+' a month'])
    assert(got[5].includes(g)&&got[5].includes(u))
    assert.deepEqual(got.slice(6),[n,60-n])
    const errors=await p.evaluate(()=>{
     const find=id=>document.getElementById(id),issues=[]
     const check=(id,v)=>{if(find(id).textContent!==v)issues.push(id+' '+v)}
     const fmt=c=>'$'+(c/100).toLocaleString('en-US',{maximumFractionDigits:0})
     for(const r of dataset[find('cost').value].years){
      find('year').value=String(r.year)
      find('year').dispatchEvent(new Event('input'))
      check('index',fmt(r.index));check('selected',fmt(r.balance))
      check('goal',fmt(4000000+(r.year-2015)*4800000))
      if(find('gap').hidden!==(![2018,2024].includes(r.year)))issues.push('warning')
      if(find('chart').querySelectorAll('circle').length!==14)issues.push('markers')
      if(find('positions').children.length!==3)issues.push('holdings')
     }
     return issues
    })
    assert.deepEqual(errors,[])
    await m()
   }
   await p.locator('.details summary').click()
   await m()
   console.log(w,refs.length,'links',40,'annual states')
  })
 }
}).catch(e=>{console.error(e.stack);process.exitCode=1})
