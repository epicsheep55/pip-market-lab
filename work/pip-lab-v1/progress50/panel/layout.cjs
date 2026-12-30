"use strict"
const {local,withBrowser,links,assert,measures,pageOf,view,fs,path}=require('../../explore/qa.cjs')
const [pin,state]=process.argv.slice(2)
const test=pageOf(__dirname,'Breakdown',pin,state==='installed')
const widths=[1280,390,320,355,430,520,600,745,746,780,901,1040]
const want=[['$8.07','65.5','19.5','1 of 4','266'],['$8.83','100.0','100.0','3 of 4','133'],['$8.78','100.0','100.0','3 of 4','155']]
const route=async(p,key)=>p.locator('[data-panel="'+key+'"]').click()
const stats=[]
withBrowser(async b=>{
 for(const w of widths){
   await local(b,test,w,w>=1040?1100:870,async p=>{
    const issues=async stage=>{
      let a=await measures(p)
      assert.deepEqual(a.issues,[],stage+' '+JSON.stringify(a.issues))
      assert(!/NaN|undefined|@@|\[object Object\]|Infinity/.test(await p.innerText('body')))
    }
    const assertCash=async idx=>{
      const have=await p.evaluate(()=>[document.querySelector('#cash').textContent,
        ...[...document.querySelectorAll('#bars [role=progressbar]')].slice(0,2).map(t=>t.getAttribute('aria-valuenow')),
        document.querySelector('#checked').textContent,document.querySelector('#sales').textContent])
      assert.deepEqual(have,want[idx])
    }
    await assertCash(1);await issues('initial')
    if(!state&&[1280,390,320].includes(w))await view(p,test,w)
    for(const i of [0,2,1]){
       await p.locator('[data-pick="'+i+'"]').click()
       await assertCash(i)
       for(const f of [200,310,3100,0]){
         await p.locator('[data-fee="'+f+'"]').click()
         const valid=await p.evaluate(({i,f})=>{
            const t=JSON.parse(document.querySelector('#facts').textContent).methods[i].prices[f]
            return [...document.querySelectorAll('#costLine b')].map(x=>Number(x.textContent.replace('$','')))
              .every((x,n)=>Math.abs(x-Number(t[['cash','no_best','no_asset','sales'][n]]))<=.005001)
         },{i,f})
         assert(valid)
       }
       await issues('rule '+i)
    }
    await p.locator('#about').focus();await p.keyboard.press('Enter')
    assert(await p.locator('#help').isVisible())
    await issues('help')
    await p.keyboard.press('Space')
    assert(!(await p.locator('#help').isVisible()))
    await route(p,'next')
    await issues('steps')
    assert.deepEqual(await p.locator('#queue [role=progressbar]').evaluateAll(ns=>ns.map(n=>n.getAttribute('aria-valuenow'))),['0.0','85.7','50.0','75.0','100.0'])
    if(!state&&[1280,390].includes(w)){await p.evaluate(()=>window.scrollTo(0,0));await view(p,test,w,'-steps')}
    await route(p,'teams')
    const identities=new Set(),sources=new Set()
    const exhaustive=w===1280||w===320
    for(const key of ['execution','costs','ideas','robustness','evidence']){
     await p.locator('[data-team="'+key+'"]').click()
     const members=p.locator('#people details')
     assert.equal(await members.count(),10)
     for(const id of await members.evaluateAll(ns=>ns.map(n=>n.dataset.owner)))identities.add(id)
     if(exhaustive){
        await members.evaluateAll(nodes=>nodes.forEach(n=>n.open=true))
        await issues('open evidence '+key)
        await members.evaluateAll(nodes=>nodes.forEach(n=>n.open=false))
     }
     await p.locator('summary').first().click()
     assert(await p.locator('#people details').first().locator('.details').isVisible())
     await issues('checks '+key)
     if(exhaustive||key==='evidence'){
       const refs=await links(p,test)
       for(const x of refs)sources.add(x.path)
     }
    }
    assert.equal(identities.size,50)
    if(exhaustive)assert(sources.size>=68,sources.size)
    if(!state&&w===1280){await p.evaluate(()=>window.scrollTo(0,0));await view(p,test,w,'-teams')}
    await route(p,'rules')
    for(const key of ['costs','ideas','robustness','all']){
      await p.locator('#which').selectOption(key)
      assert.equal(await p.locator('#roster tr').count(),key==='all'?25:8)
      for(const [n,f] of ['cash','extra','no_best','no_asset','recent'].entries()){
        await p.locator('#order').selectOption(f)
        const all=await p.locator('#roster tr').evaluateAll((ns,i)=>ns.map(r=>Number(r.cells[i+2].innerText.replace('$',''))),n)
        assert(all.every((x,i)=>!i||x<=all[i-1]+1e-9))
      }
    }
    await issues('ranked')
    await route(p,'monitor')
    await assertCash(1)
    stats.push({width:w,owners:identities.size,links:sources.size,filters:20,fees:12,issues:0})
    console.log(w,identities.size,sources.size,'ok')
   })
 }
 const report=path.join(__dirname,'Layout-'+pin.slice(0,12)+'.json')
 const content=JSON.stringify({pin,views:stats},null,2)+'\n'
 if(!fs.existsSync(report))fs.writeFileSync(report,content,{flag:'wx'})
 assert.equal(fs.readFileSync(report,'utf8'),content)
}).catch(e=>{console.error(e.stack);process.exitCode=1})
