"use strict"
const {local,withBrowser,links,assert,measures,pageOf,view}=require('../../explore/qa.cjs')
const [pin,state]=process.argv.slice(2)
const test=pageOf(__dirname,'MorningDec',pin,state==='installed')
const widths=[1280,390,320,359,360,430,530,531,720,790,791,925,1070]
const fields=['buy','sell','gross','fee','slip','net','end']
const wanted={'10':['$1.001','$0.999','+71.36¢','−31.99¢','−32.42¢','+6.95¢','$8.07'],
              '40':['$1.004','$0.996','+71.47¢','−31.92¢','−128.10¢','−88.55¢','$7.11']}
withBrowser(async browser=>{
 for (const width of widths) await local(browser,test,width,width===1280?1160:870,async page=>{
  const refs=await links(page,test)
  assert.equal(refs.length,3)
  async function check(k) {
    assert.deepEqual((await measures(page)).issues,[])
    assert(!(await page.innerText('body')).match(/@@|NaN|undefined/))
    assert.equal(await page.getAttribute('button[aria-pressed="true"]','data-k'),k)
    assert.deepEqual(await page.evaluate(fs=>fs.map(id=>document.getElementById(id).textContent),fields),wanted[k])
  }
  await check('10')
  if(!state&&[1280,390,320].includes(width)) await view(page,test,width)
  await page.keyboard.press('Tab')
  await page.keyboard.press('Tab')
  await page.keyboard.press('Enter')
  await check('40')
  await page.locator('button').first().click()
  await check('10')
  console.log(width,refs.length,fields.length,3)
 })
}).catch(e=>{console.error(e.stack);process.exitCode=1})
