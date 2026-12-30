"use strict"
const {local,withBrowser,links,assert,measures,pageOf,view,fs,path}=require('../../explore/qa.cjs')
const [pin,state]=process.argv.slice(2)
const test=pageOf(__dirname,'Growth',pin,state==='installed')
const main=JSON.parse(fs.readFileSync(path.join(__dirname,'Evidence.json'),'utf8'))
const widths=[1280,390,320,360,393,500,540,650,775,776,840,960,1001,1100]
let stats=[]
const click=(p,key)=>p.locator('[data-view="'+key+'"]').click()
withBrowser(async b=>{
 for(const w of widths){
   await local(b,test,w,w>=1000?1140:910,async p=>{
    const issues=async stage=>{
      const a=await measures(p)
      assert.deepEqual(a.issues,[],stage+' '+JSON.stringify(a.issues))
      assert(!/NaN|undefined|@@|\[object Object\]|Infinity/.test(await p.innerText('body')))
      const hidden=await p.evaluate(()=>Array.from(document.querySelectorAll('button, summary, select, input')).filter(e=>e.getClientRects().length&&!e.closest('[hidden]')&&e.getBoundingClientRect().height<32).map(e=>e.id))
      assert.deepEqual(hidden,[])
    }
    const snap=async(mark='')=>{if(!state&&[320,390,1280].includes(w)){await p.evaluate(()=>window.scrollTo(0,0));await view(p,test,w,mark)}}
    await issues('first')
    assert.equal(await p.innerText('#cash'),'$9.32')
    assert.equal(await p.locator('#sales').innerText(),'138')
    assert.equal(await p.locator('#months').innerText(),'10 / 16')
    assert.equal(await p.locator('#score strong').innerText(),'3 / 4 · 75%')
    assert.equal(await p.locator('#pressures .press:nth-child(3) strong').first().innerText(),'77%')
    await snap()
    const refs=await links(p,test)
    assert.equal(refs.length,22)
    assert.equal(new Set(refs.map(a=>a.path)).size,21)
    await p.locator('#why').focus();await p.keyboard.press('Enter')
    assert(await p.locator('#help').isVisible())
    await issues('explanation')
    await p.keyboard.press('Space')
    assert(!(await p.locator('#help').isVisible()))
    await p.locator('#cursor').focus();await p.keyboard.press('Home')
    assert((await p.locator('#record').innerText()).includes('$8.0000'))
    await p.keyboard.press('ArrowRight')
    assert((await p.locator('#record').textContent()).includes('1 / 138'))
    await p.keyboard.press('End')
    assert((await p.locator('#record').textContent()).includes('138 / 138'))
    await p.locator('#p-recent').click()
    assert.equal(await p.innerText('#cash'),'$7.85')
    await snap('-loss')
    await p.locator('#p-early').click()
    assert.equal(await p.innerText('#cash'),'$8.86')
    const counts=await p.evaluate(()=>{
       const db=JSON.parse(document.getElementById('facts').textContent)
       let qa=0
       function need(condition,reason){if(!condition)throw new Error(reason)}
       const get=s=>document.querySelector(s)
       for(let key of Object.keys(db.methods)){
         const s=get('#pick')
         s.value=key
         s.dispatchEvent(new Event('change'))
         for(const p of ['early','later','recent']){
           get('#p-'+p).click()
           const exp=db.methods[key][p]
           need(get('#sales').innerText==exp.settings[0].trades,'sales')
           need(get('#score strong').innerText===exp.passes+' / 4 · '+exp.passes*25+'%','score')
           need(Math.abs(+get('#cash').innerText.slice(1)-Number(exp.settings[0].cash))<=.005001,'cash')
           need(get('#months').innerText===exp.settings[0].months+' / '+exp.settings[0].allMonths,'months')
           need([...document.querySelectorAll('#pressures .track')].every((q,i)=>q.getAttribute('aria-valuenow')==exp.covers[i]),'bars')
           for(const size of ['0','200','310','3100']){
              get('[data-fee="'+size+'"]').click()
              const names=['cash','best','asset','passive','trades']
              const have=Array.from(document.querySelectorAll('#stress b'),x=>+x.textContent.replace('$',''))
              need(have.length===5 && have.every((n,j)=>Math.abs(n-Number(exp.settings[size][names[j]]))<.000051),'fees')
              qa++
           }
         }
       }
       return qa
    })
    assert.equal(counts,108)
    await issues('costs')
    await click(p,'repeat')
    await p.selectOption('#rep-method','continuation')
    await p.selectOption('#rep-period','later')
    await p.selectOption('#rep-price','0')
    await issues('repeat')
    assert((await p.innerText('#rolling')).includes('0 / 39'))
    assert((await p.innerText('#monthless')).includes('Oct 2025'))
    assert.equal(await p.locator('#month-tiles button').count(),17)
    await snap('-repeat')
    await p.locator('#month-tiles button').first().click()
    assert((await p.innerText('#month-detail')).includes('Aug 2025'))
    await p.selectOption('#rep-period','recent')
    await issues('few')
    assert.equal(await p.locator('#rolling .track').count(),0)
    assert.equal(await p.locator('#missing-market b').count(),0)
    const study=await p.evaluate(()=>{
       const db=JSON.parse(document.getElementById('facts').textContent)
       const get=key=>document.getElementById(key)
       const set=(id,v)=>{get(id).value=v;get(id).dispatchEvent(new Event('change'))}
       const need=(b,desc)=>{if(!b)throw Error(desc)}
       let n=0,m=0,partial=0,few=0
       for(const method of Object.keys(db.details)){
         set('rep-method',method)
         for(const [span,charges] of Object.entries(db.details[method])){
           set('rep-period',span)
           for(const [price,z]of Object.entries(charges)){
             set('rep-price',price)
             const h=z.hundred
             const a=z.monthly
             need(get('why-longer').hidden===(method!=='continuation'),'hold')
             const blocks=[...get('month-tiles').children]
             need(blocks.length===a.months.length,'months')
             need(get('month-rate').innerText.includes(a.wins+' / '+a.count),'wins')
             for(const [i,block]of blocks.entries()){
                const named=a.months[i]
                need(block.dataset.month===named.month&&block.classList.contains('partial')===named.partial,'tile')
                partial+=Number(named.partial)
                if(i===0||i===blocks.length-1){
                  block.click()
                  need(block.getAttribute('aria-pressed')==='true','month toggle')
                }
                m++
             }
             const tests=[...get('rolling').querySelectorAll('.counter')]
             if(!h.count){
               need(tests.length===0&&get('rolling').innerText.includes('Only '),'few')
               few++
             }else{
               need(tests.length===3,'3 checks')
               for(const [i,case0]of h.outcomes.entries()){
                  const target=Math.round(case0.positive/h.count*1000)/10
                  need(tests[i].innerText.includes(case0.positive+' / '+h.count),'100 count')
                  need(Math.abs(Number(tests[i].querySelector('.track').getAttribute('aria-valuenow'))-target)<.101,'ratio')
               }
             }
             if(method==='continuation'){
                const subs=get('missing-market').querySelectorAll('b')
                need(subs.length===(span==='recent'?0:8),'exclusions')
                for(const [i,expected]of Object.values(db.absence[span]?.[price]||{}).entries()){
                   need(Math.abs(Number(subs[i].innerText.slice(1))-Number(expected))<=.000051,'amount')
                }
             }
             n++
           }
         }
       }
       return {n,m,partial,few}
    })
    assert.deepEqual(study,{n:54,m:630,partial:72,few:20})
    await p.selectOption('#rep-method','continuation')
    await p.selectOption('#rep-period','early')
    await issues('early repeat')
    await click(p,'compare')
    await issues('compare')
    assert.equal(await p.locator('[data-select]').count(),9)
    await snap('-compare')
    await p.locator('[data-select="original"]').click()
    assert.equal(await p.locator('#pick').inputValue(),'original')
    await p.locator('#p-later').click()
    assert.equal(await p.innerText('#cash'),'$8.07')
    assert.equal(await p.innerText('#score strong'),'1 / 4 · 25%')
    await click(p,'teams')
    assert.equal(await p.locator('details').count(),5)
    assert.deepEqual(await p.locator('summary .metric').allTextContents(),['0 / 100 · 0%','3 / 4 · 75%','1 / 2 · 50%','6 / 7 · 85.7%','2 / 2 · 100%'])
    for(const summary of await p.locator('summary').all())await summary.click()
    assert.equal(await p.locator('details[open]').count(),5)
    await issues('staff')
    await snap('-teams')
    stats.push({w,study,comparisons:counts,links:refs.length,assignments:5,issues:0})
    console.log(w,'ok')
   })
 }
 const report=path.join(__dirname,'Layout-'+pin.slice(0,12)+'.json')
 const data=JSON.stringify({pin,stats},null,2)+'\n'
 if(!fs.existsSync(report))fs.writeFileSync(report,data,{flag:'wx'})
 assert.equal(fs.readFileSync(report,'utf8'),data)
}).catch(e=>{console.error(e.stack);process.exitCode=1})

