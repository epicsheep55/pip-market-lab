const {withBrowser}=require('../../pip-next-lab/lab.cjs')
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const {pathToFileURL}=require('node:url')
const target=process.argv[2]||'', quick=process.argv[3]==='quick'
assert(/^(?:live|review-[0-9a-f]{8})$/.test(target))
const location=path.resolve(__dirname,target==='live'?'../../../outputs/Pip-Choices':target)
const file=pathToFileURL(path.join(location,'Research.html')).href
async function run(b){
 const sizes=quick?[1440,390]:[1440,1080,961,851,843,650,580,511,482,390,340,320]
 let paths=0,gaps=0,points=0,rows=0
 const errors=[],overflow=[]
 for(const w of sizes){
  const ctx=await b.newContext({viewport:{width:w,height:w>800?1080:835},locale:'en-US',colorScheme:'dark',offline:true,serviceWorkers:'block'})
  const page=await ctx.newPage()
  page.on('pageerror',e=>errors.push(e.message))
  page.on('console',msg=>{if(msg.type()==='error')errors.push(msg.text().slice(0,120))})
  page.on('request',q=>{if(!q.url().startsWith(file)&&!q.url().startsWith('data:'))errors.push('unexpected connection')})
  page.setDefaultTimeout(3600)
  await page.goto(file)
  await page.evaluate(()=>document.fonts.ready)
  const txt=id=>page.locator('#'+id).innerText()
  const wait=()=>page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))))
  const check=async name=>{
    const problems=await page.evaluate(()=>[...document.querySelectorAll('body,main,.panel,button,.row,.step,.fig,.titlebar,.tag,h2,h3,p,.balance,#strip,#metrics,.change,#chart,.heading')].filter(k=>k.scrollWidth>k.clientWidth+1).map(k=>[k.id||k.className||k.nodeName,k.scrollWidth-k.clientWidth,k.innerText.slice(0,31)]))
    if(problems.length)overflow.push({w,name,problems})
    assert.equal(await page.locator('svg [fill="undefined"]').count(),0)
  }
  await wait();await check('initial')
  assert.equal(await txt('total'),'$8.08')
  assert.match(await txt('when'),/Jan 2026.*Jun 2026/i)
  assert.match(await txt('later'),/Jul 2026/i)
  if([1440,390,851].includes(w))await page.screenshot({path:path.resolve(__dirname,'../logs/choices-'+target+'-'+w+'.png'),fullPage:true})
  if([1440,390].includes(w)){
    for(const link of await page.locator('a[href]').evaluateAll(aa=>aa.map(n=>n.getAttribute('href')))){
      if(link.startsWith('#'))assert.equal(await page.locator(link).count(),1)
      else if(!link.startsWith('..')||target==='live')assert(fs.statSync(path.resolve(location,link)).isFile())
    }
    const out=await page.evaluate(()=>{
      const $=id=>document.getElementById(id)
      const set=(id,val)=>{$(id).value=val;$(id).dispatchEvent(new Event('change'))}
      let paths=0,gaps=0,points=0,rows=0
      const d=JSON.parse($('data').textContent)
      for(const [basket,book]of Object.entries(d.outcome)){
        set('basket',basket)
        for(const x of book.portfolios){
          set('split',x.division)
          document.querySelector('button[data-case="'+x.scenario+'"]').click()
          document.querySelector('button[data-key="'+x.policy+'"]').click()
          paths++
          if(x.net==null)gaps++
          const result=x.net==null?'Unknown':'$'+(8+x.net/1e6).toFixed(2)
          if($('total').innerText!==result)throw Error('total mismatch')
          if($('strip').children.length!==book.months.length)throw Error('dates')
          if($('chart').innerHTML.match(/NaN|undefined|Infinity/))throw Error('plot')
          for(const i of book.months.keys()){
            $('strip').children[i].click()
            points++
            const month=x.reports[i]
            if(month)rows++
            const desc=$('observed').innerText
            if(!month&&desc!=='Account stopped earlier')throw Error('continued')
            if(month&&month.net==null&&desc!=='Position price missing')throw Error('gap')
            if(month&&month.net!=null){
              if(month.closes>0&&!desc.startsWith(month.closes+' '))throw Error('sales mismatch')
              if(month.closes===0&&desc!==(month.arm?'Rule selected · no trade':'Stayed in cash'))throw Error('cash state')
            }
            if($('cashflow').innerHTML.match(/NaN|undefined|Infinity/))throw Error('cash')
          }
        }
      }
      return {paths,gaps,points,rows}
    })
    assert.deepEqual(out,{paths:225,gaps:45,points:3945,rows:3405})
    paths+=out.paths;gaps+=out.gaps;points+=out.points;rows+=out.rows
    await page.click('#reset')
  }
  await page.click('button[data-case="stress"]')
  assert.equal(await txt('total'),'$6.99')
  await page.click('button[data-case="standard"]')
  await page.click('button[data-key="retire"]')
  assert.equal(await txt('total'),'$7.55')
  assert.match(await txt('chosen'),/Adaptive mix/)
  await page.click('button[data-key="resilient"]')
  assert.match(await txt('fragile'),/No month earned a profit/)
  await page.click('button[data-key="retire"]')
  await page.selectOption('#basket','solana')
  assert.equal(await txt('total'),'Unknown')
  assert.equal(await txt('observed'),'Position price missing')
  await page.click('#next')
  assert.equal(await txt('observed'),'Account stopped earlier')
  await page.click('summary')
  assert.equal(await page.locator('#checks tr').count(),8)
  assert.equal(await page.locator('#checks tr:first-child td:last-child').innerText(),'Fail')
  assert.equal(await page.locator('#checks tr td.unclear').count(),7)
  await check('gap')
  await page.selectOption('#split','immediate')
  await page.click('button[data-key="fixed"]')
  assert.equal(await txt('total'),'$6.73')
  await page.click('#reset')
  await page.selectOption('#split','immediate')
  assert.match(await txt('metrics'),/\$0\.2243/)
  assert.match(await txt('checks'),/109 sales/)
  assert.match(await txt('checks'),/93 sales/)
  await page.click('button[data-key="exclude"]')
  assert.equal(await page.locator('#checks tr td:last-child').allInnerTexts().then(x=>x.filter(z=>z==='Outside test').length),8)
  await check('protected')
  assert.deepEqual(errors,[])
  await ctx.close()
 }
 if(overflow.length)console.error(JSON.stringify(overflow).slice(0,530))
 assert(overflow.length===0)
 console.log(JSON.stringify({target,sizes,paths,gaps,rows,points,errors}))
}
withBrowser(run).catch(e=>{console.error(e.stack.slice(0,760));process.exitCode=1})
