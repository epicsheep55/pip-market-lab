'use strict'
const {path,local,withBrowser,links,assert,fs,digest,measures,pageOf,view}=require('../../../explore/qa.cjs')
const [pin,phase]=process.argv.slice(2)
assert(!phase||phase==='installed')
const test=pageOf(__dirname,'ScanReview',pin,phase==='installed')
const source=fs.readFileSync(test.p,'utf8')
const pkg=JSON.parse(source.split('const packet=')[1].split(';\nconst $=')[0])
const widths=[1280,390,320,375,510,659,660,661,760,850,912,1440]
const state=async p=>{
 const m=await measures(p);assert.deepEqual(m.issues,[])
 assert(m.hot.every(t=>t[2]>=36))
 assert(!/undefined|@@|NaN|Infinity/.test(await p.innerText('body')))
 assert.equal(await p.evaluate(()=>document.querySelectorAll('[id]').length===new Set([...document.querySelectorAll('[id]')].map(e=>e.id)).size),true)
 assert.equal((await links(p,test)).length,3)
}
let views=0,inspected=0,tested_rows=0
const sources=pkg.observed?2:1
async function inspect(p,d,sky,track,grouped,deep){
 const groups=track==='all'?d.groups:d.tracks[+track].groups
 const ids=groups.flatMap(r=>r.indices)
 const want=grouped?groups.map(q=>q.indices):ids.map(k=>[k])
 const rows=await p.evaluate(()=>{
  const pick=k=>document.getElementById(k).textContent
  const tag=k=>document.getElementById(k).getAttribute('aria-pressed')
  const $=e=>document.getElementById(e)
  return {totals:pick('totals'),n:+pick('count'),q:+pick('prices'),a:+pick('risks'),change:+pick('changes'),fiction:document.body.dataset.fiction,show:!$('disclaimer').hidden,group:tag('group'),raw:tag('separate'),records:[...document.querySelectorAll('#feed>li')].map(li=>({rows:[...li.querySelectorAll('.original')].map(r=>+r.dataset.row),state:li.querySelector('.state').dataset.value,quoted:li.querySelector('.labels span+span').innerText,keys:li.querySelector('.nums').textContent}))}
 })
 assert.equal(rows.n,ids.length);assert.equal(rows.q,ids.filter(i=>d.rows[i].quote).length)
 assert.equal(rows.a,groups.filter(r=>r.state==='approved').length)
 assert.equal(rows.change,groups.filter(q=>q.changed.length>0).length)
 const jumps=groups.filter(k=>k.changed.some(x=>x!=='migration_at')).map(g=>g.first);
 assert.deepEqual(await p.locator('#goChanges button').evaluateAll(z=>z.map(b=>+b.dataset.target)),jumps)
 if(!sky&&track==='all'){
  assert.deepEqual(jumps,[8,22,58])
  assert((await p.locator('#explain').innerText()).includes('34 updated only'))
  assert((await p.locator('#changeTitle').innerText()).includes('38 repeat checks'))
  assert.equal(await p.locator('[data-refresh=yes]').count(),34)
 }
 assert.equal(rows.fiction,String(sky));assert.equal(rows.show,sky)
 assert.equal(rows.group,String(grouped));assert.equal(rows.raw,String(!grouped))
 assert.deepEqual(rows.records.map(x=>x.rows),want)
 for(const [j,x]of rows.records.entries()){
  const r=x.rows[0];const group=groups.find(t=>t.indices.includes(r))
  assert.equal(x.state,group.state)
  assert.equal(x.quoted,d.rows[r].quote?'Quote available':'No usable quote')
  assert.equal(x.keys,x.rows.map(k=>'#'+k).join(' · '))
 }
 views++;tested_rows+=ids.length
 if(deep){
  const seen=await p.evaluate(()=>[...document.querySelectorAll('.original')].map(q=>[+q.dataset.row,Object.fromEntries(Array.from(q.querySelectorAll('.raw div'),v=>[v.querySelector('dt').textContent,v.querySelector('dd').textContent]))]))
  assert.deepEqual(seen,ids.map(i=>[i,Object.fromEntries(Object.entries(d.rows[i]).map(([k,v])=>[k,v===null?'Unknown (null)':String(v)]))]))
  await state(p)
 }
}
withBrowser(async b=>{
 for(const w of widths)await local(b,test,w,w>800?1000:880,async p=>{
  for(const src of (pkg.observed?['observed','example']:['example'])){
   const sky=src==='example',d=pkg[src].model
   if(pkg.observed)await p.locator(sky?'#fiction':'#observed').click()
   assert.equal(await p.locator('#market option').count(),1+d.tracks.length)
   await inspect(p,d,sky,'all',true,true)
   if(!phase&&[390,1280].includes(w))await view(p,test,w,sky?'Fiction':'Saved')
   if(!sky){
    for(const idx of [8,22,58]){
     const jump=p.locator('#goChanges [data-target="'+idx+'"]')
     await jump.focus();await p.keyboard.press('Enter')
     assert.equal(await p.evaluate(()=>+document.activeElement.dataset.row),idx)
     const target=p.locator('.original[data-row="'+idx+'"]')
     assert(await target.isVisible());await target.locator('.returnIndex').click()
     assert(await jump.evaluate(t=>document.activeElement===t))
     await target.evaluate(t=>{t.closest('details.group').open=false})
    }
   }
   await p.locator('.legend summary').click();await state(p);await p.locator('.legend summary').click()
   let first=p.locator('details.group').first()
   const summary=first.locator(':scope > summary')
   await summary.focus();await p.keyboard.press('Enter')
   await p.waitForFunction(()=>document.querySelector('details.group > summary').getAttribute('aria-expanded')==='true')
   assert.equal(await summary.evaluate(z=>document.activeElement===z),true)
   assert.equal(await first.locator('.original').first().isVisible(),true)
   await first.locator('.sourceRows summary').first().click();await state(p);inspected++
   const prev=p.locator('.original button[data-previous]')
   if(await prev.count()){
    const go=prev.last()
    const j=await go.getAttribute('data-previous')
    await go.evaluate(el=>{el.closest('details.group').open=true});await go.click()
    assert.equal(await p.evaluate(()=>document.activeElement.dataset.row),j)
    assert(await p.locator('.original[data-row="'+j+'"]').isVisible())
    inspected++
   }
   if(sky){
    await p.locator('#market').selectOption('0')
    await inspect(p,d,sky,'0',true,true)
    const item=p.locator('details.group').first()
    assert.deepEqual(await item.locator('.original').evaluateAll(es=>es.map(q=>+q.dataset.row)),[0,2,4])
    await item.locator(':scope > summary').click();await state(p)
    if(!phase&&[390,1280].includes(w))await view(p,test,w,'Expanded')
   }
   const exhaustive=[390,1280].includes(w)
   const choices=exhaustive?['all',...d.tracks.map((_,j)=>String(j))]:['all',String(d.tracks.length-1)]
   for(const track of choices){
    await p.locator('#market').selectOption(track)
    for(const g of [false,true]){
     await p.locator(g?'#group':'#separate').click()
     await inspect(p,d,sky,track,g,track==='all'||track==='0')
    }
   }
  }
 })
 const receipt={pin,reader:digest(__filename),widths,views,sources,inspected,tested_rows,no_requests:true,privacy_mode:true}
 const target=path.join(__dirname,'QA-'+pin.slice(0,12)+(phase?'-installed':'-draft')+'.json')
 const raw=JSON.stringify(receipt,null,2)+'\n'
 if(!fs.existsSync(target))fs.writeFileSync(target,raw,{flag:'wx'})
 assert.equal(fs.readFileSync(target,'utf8'),raw)
 console.log('PASS',widths.length,'widths',views,'views',inspected,'details and links',tested_rows,'displayed rows')
}).catch(ex=>{console.error(ex);process.exitCode=1})
