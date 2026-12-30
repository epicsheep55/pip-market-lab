"use strict"
const {local,withBrowser,links,assert,measures,pageOf,view,fs,path}=require('../../explore/qa.cjs')
const [pin,state]=process.argv.slice(2)
const test=pageOf(__dirname,'Results',pin,state==='installed')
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
    assert.equal(await p.innerText('#cash'),'$9.06')
    assert.equal(await p.locator('#sales').innerText(),'211')
    assert.equal(await p.locator('#months').innerText(),'10 / 16')
    assert.equal(await p.locator('#score strong').innerText(),'3 / 4 · 75%')
    assert.equal(await p.locator('#pressures .press:nth-child(3) strong').first().innerText(),'69.3%')
    await snap()
    const refs=await links(p,test)
    assert.equal(refs.length,14)
    assert.equal(new Set(refs.map(a=>a.path)).size,13)
    await p.locator('#why').focus();await p.keyboard.press('Enter')
    assert(await p.locator('#help').isVisible())
    await issues('explanation')
    await p.keyboard.press('Space')
    assert(!(await p.locator('#help').isVisible()))
    await p.locator('#cursor').focus();await p.keyboard.press('Home')
    assert((await p.locator('#record').innerText()).includes('$8.0000'))
    await p.keyboard.press('ArrowRight')
    assert((await p.locator('#record').textContent()).includes('1 / 211'))
    await p.keyboard.press('End')
    assert((await p.locator('#record').textContent()).includes('211 / 211'))
    await p.locator('#p-recent').click()
    assert.equal(await p.innerText('#cash'),'$7.84')
    await snap('-loss')
    await p.locator('#p-early').click()
    assert.equal(await p.innerText('#cash'),'$8.34')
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
    assert.equal(counts,96)
    await issues('costs')
    await click(p,'compare')
    await issues('compare')
    assert.equal(await p.locator('[data-select]').count(),8)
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
    stats.push({w,comparisons:counts,links:refs.length,assignments:5,issues:0})
    console.log(w,'ok')
   })
 }
 const report=path.join(__dirname,'Layout-'+pin.slice(0,12)+'.json')
 const data=JSON.stringify({pin,stats},null,2)+'\n'
 if(!fs.existsSync(report))fs.writeFileSync(report,data,{flag:'wx'})
 assert.equal(fs.readFileSync(report,'utf8'),data)
}).catch(e=>{console.error(e.stack);process.exitCode=1})
