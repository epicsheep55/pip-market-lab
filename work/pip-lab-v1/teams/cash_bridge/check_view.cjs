// Offline checks for the local comparison. No browser, network or external packages.
const assert = require("node:assert/strict")
const fs = require("node:fs")
const path = require("node:path")
const crypto = require("node:crypto")
const vm = require("node:vm")
const readline = require("node:readline")
const file = name => path.join(__dirname,name)
const bytes = name => fs.readFileSync(file(name))
const sha = name => crypto.createHash("sha256").update(bytes(name)).digest("hex")
const content = bytes('Bills.html').toString()
const evidence = JSON.parse(bytes('Summary.json'))
const hash = name => assert.equal(sha(name),evidence.files[name])
hash('Accounts.csv')
hash('Months.csv')
assert(!/\b(src|action|srcset|onload|onclick|formaction)\s*=|https?:\/\/|javascript:|postMessage|XMLHttpRequest|fetch\(|localStorage|navigator\.|window\.open|innerHTML|eval\(/i.test(content))
assert(content.includes("default-src 'none'"))
assert(content.includes('name="viewport"'))
for (const m of content.matchAll(/href="([^"]+)"/g)) assert(fs.statSync(file(m[1])).isFile())
const matches = Array.from(content.matchAll(/<script(?: [^>]+)?>([\s\S]*?)<\/script>/g),m=>m[1])
assert.equal(matches.length,2)
const raw = JSON.parse(matches[0])
class Element {
  constructor(kind){
    this.kind=kind
    this.children=[]
    this.events={}
    this.attrs={}
  }
  setAttribute(name,value){this.attrs[name]=value}
  append(...v){this.children.push(...v)}
  addEventListener(type,fn){this.events[type]=fn}
  replaceChildren(){this.children=[]}
}
const controls = {}
for(const m of content.matchAll(/<(\w+)[^>]*?\sid="([\w]+)"/g)){
  assert(!(m[2] in controls))
  controls[m[2]]=new Element(m[1])
}
const variants=[]
for(const m of content.matchAll(/<select id="(\w+)">([\s\S]*?)<\/select>/g)){
  const opts = Array.from(m[2].matchAll(/value="([\w]+)"/g),r=>r[1])
  variants.push([m[1],opts])
  controls[m[1]].value=opts[0]
}
assert.deepEqual(variants.map(x=>x[1].length),[6,2,2,7])
controls.payload.textContent=matches[0]
const doc={
  getElementById(id){assert(controls[id],id);return controls[id]},
  createElement(kind){return new Element(kind)},
  createTextNode(text){return text}
}
new vm.Script(matches[1]).runInNewContext({document:doc},{timeout:2500})
const money = x => '$'+(x/100).toLocaleString('en-US',{minimumFractionDigits:2, maximumFractionDigits:2})
const signs = x => (x<0?'−':x>0?'+':'')+money(Math.abs(x))
const shown = (id,expected)=>assert.equal(controls[id].textContent,expected,id)
shown('complete','54 / 54')
shown('change','−$29,258.18')
shown('miss','$0.00')
let interactions=0, selections=0, scenarios=0
const dates = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ')
function exercise(idx,keys){
  if(idx < variants.length){
    const [name,opts]=variants[idx]
    for(const opt of opts){
      controls[name].value=opt
      controls[name].events.change()
      selections++
      exercise(idx+1,keys.concat([opt]))
    }
    return
  }
  scenarios++
  const result = raw[keys.join('|')]
  assert(result)
  shown('complete',result.full+' / 54')
  shown('miss',money(result.gap))
  shown('change',signs(result.wealth_change))
  shown('start',money(result.switch_wealth))
  shown('totalPay',signs(result.income))
  shown('totalGain',signs(result.phase_gain))
  shown('totalPaid',signs(-result.paid))
  shown('finish',money(result.final_wealth))
  assert(controls.baseline.textContent.includes(result.original.full+' of 54'))
  assert(controls.baseline.textContent.includes(money(result.original.gap)))
  assert(controls.drag.textContent.includes(signs(result.gain-result.original.gain)))
  const years=controls.calendar.children.slice(1)
  assert.deepEqual(years.map(y=>y.children.length),[13,13,13,13,7])
  const cells=years.flatMap(y=>y.children.slice(1))
  const initial=Math.max(0,result.rows.findIndex(r=>r[11]>0))
  assert.equal(cells[initial].attrs['aria-pressed'],'true')
  result.rows.forEach((r,i)=>{
    const button=cells[i]
    assert.equal(button.kind,'button')
    assert.equal(button.className,r[11]>0?'short':r[12]?'good':'draw')
    assert(button.attrs['aria-label'].startsWith(dates[i%12]))
    button.events.click()
    interactions++
    assert.equal(cells.filter(b=>b.attrs['aria-pressed']==='true').length,1)
    assert.equal(button.attrs['aria-pressed'],'true')
    shown('detailTitle',dates[i%12]+' '+(2022+Math.floor(i/12)))
    shown('in',money(r[3]));shown('out',money(r[6]));shown('earned',money(r[2]))
    shown('released',money(r[4]));shown('paid',money(r[5]));shown('pending',money(r[7]))
    shown('gain',signs(r[8]))
    const note=controls.monthNote.textContent
    assert(note.includes(r[11]?money(r[11]):'Paid in full'))
    assert(note.includes(money(r[10])))
  })
}
exercise(0,[])
assert.equal(interactions,9072)
assert.equal(scenarios,168)
const cents = x=>Math.round(Number(x)*100)
let accountRows=0, monthRows=0, checked=0
async function verify(name){
  const input=fs.createReadStream(file(name),{encoding:'ascii'})
  const data=readline.createInterface({input,crlfDelay:Infinity})
  let headers
  for await(const line of data){
    assert(!line.includes('"'))
    if(!headers){headers=line.split(',');continue}
    const row=line.split(',')
    assert.equal(row.length,headers.length)
    const field=k=>row[headers.indexOf(k)]
    if(field('start')!=='2017-01'||field('contribution')==='0'||!['bridge','original'].includes(field('policy')))continue
    const k=[field('strategy'),field('contribution'),field('cost'),field('omit')==='none'?field('shock'):field('omit')].join('|')
    if(name==='Accounts.csv'){
      const account=field('policy')==='bridge'?raw[k]:raw[k].original
      for(const [tag,val] of Object.entries(account)){
        if(tag==='rows'||tag==='original') continue
        if(tag==='omission') assert.deepEqual(val,[field('omit_from'),field('omit_to')])
        else assert.equal(val,tag==='full'?Number(field(tag)):cents(field(tag)))
        checked++
      }
      accountRows++
    } else if(field('policy')==='bridge' && +field('n')>=61){
      const data=raw[k].rows[Number(field('n'))-61]
      const expected=[field('deadline'),field('release_day')]
      for(const tag of ['income','carry_open','released','paid','carry','allocated','gain','closing','fees','gap'])expected.push(cents(field(tag)))
      expected.push(Number(+field('income')+Number(field('gain'))>=4000))
      assert.deepEqual(data,expected)
      monthRows++
      checked+=data.length
    }
  }
}
async function main(){
  await verify('Accounts.csv')
  await verify('Months.csv')
  assert.equal(accountRows,336)
  assert.equal(monthRows,9072)
  const proof={scenarios,selections,interactions,accountRows,monthRows,checked,
    method:'Offline JavaScript with an in-memory model of the page controls. No visual browser inspection.',
    files:Object.fromEntries(['Bills.html','View.template','view.py','check_view.cjs','Summary.json'].map(p=>[p,sha(p)]))}
  const text=JSON.stringify(proof,null,2)+'\n'
  if(!fs.existsSync(file('ViewCheck.json'))) fs.writeFileSync(file('ViewCheck.json'),text,{flag:'wx'})
  assert.equal(bytes('ViewCheck.json').toString(),text)
  console.log(text)
}
main().catch(err=>{console.error(err);process.exitCode=1})
