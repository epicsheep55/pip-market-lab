'use strict'
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const {pathToFileURL}=require('node:url')
const {withBrowser}=require('../../../pip-next-lab/lab.cjs')
const target=pathToFileURL(path.join(__dirname,'Chart.svg')).href
withBrowser(async b=>{
 const context=await b.newContext({viewport:{width:860,height:508},offline:true,serviceWorkers:'block'})
 const page=await context.newPage()
 const issues=[]
 page.on('request',r=>{if(r.url()!==target)issues.push(r.url())})
 page.on('pageerror',e=>issues.push(e.name))
 await page.goto(target)
 const boxes=await page.$$eval('text',els=>els.map(e=>{
  const b=e.getBoundingClientRect()
  return [b.left,b.top,b.right,b.bottom,e.textContent]
 }))
 assert.deepEqual(issues,[])
 for(let i=0;i<boxes.length;i++){
  const [l,t,r,bot]=boxes[i]
  assert(l>0&&t>0&&r<860&&bot<508)
  for(let j=0;j<i;j++){
   const [l1,t1,r1,bot1]=boxes[j]
   assert(l>=r1||l1>=r||bot<=t1||bot1<=t,[i,j])
  }
 }
 const pic=await page.screenshot()
 const dest=path.join(__dirname,'Preview.png')
 if(!fs.existsSync(dest))fs.writeFileSync(dest,pic,{flag:'wx'})
 assert.deepEqual(fs.readFileSync(dest),pic)
 console.log('verified',boxes.length,'bounds')
 await context.close()
}).catch(e=>{console.error(e.message);process.exitCode=1})
