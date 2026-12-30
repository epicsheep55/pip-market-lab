'use strict'
const $=k=>document.getElementById(k), data=JSON.parse($('data').textContent),doc=data.report,links=data.links,states=data.frames;
const t=doc.counts,base=t.baseline,ext=t.expanded
const write=(id,v)=>{$(id).textContent=v}
const el=(parent,name,txt,cls)=>{let n=document.createElement(name);if(txt!=null)n.textContent=txt;if(cls)n.className=cls;parent.appendChild(n);return n}
const f=v=>{if(v==null)return null;const [a,b]=String(v).split('/');return Number(a)/Number(b||1)};
function cents(v){
 if(v==null)return 'Unknown'
 const a=f(v)/1e4
 if(a===0)return '0¢'
 return (a>0?'+':'−')+(Math.abs(a)<.0001?'<0.0001':Math.abs(a).toFixed(4))+'¢'
}
const paint=v=>f(v)>0?'gain':f(v)<0?'loss':''
const labels={missing:'Missing',unchanged:'Same price',added:'Recovered'}
const due={'1a':'19:08','1b':'19:25','2a':'19:36','2b':'19:53'}
const clock=k=>states[k].clock===null?'Unavailable':new Date(states[k].clock*1000+7200000).toISOString().slice(11,19)
const why=(k)=>({
 'boundary or more ticks needed':'The estimate reached the edge of the verified price interval.',
 'start near boundary':'The starting price was too close to a boundary.',
 'no bank':'A public pool reading was unavailable.',
 'time or slot unavailable':'The observations did not form a valid time pair.',
 'tick arrays unavailable':'The nearby liquidity records could not be verified.',
 'purchase unavailable':'There was no prior purchase quantity.',
 'invalid pool':'The pool check failed.',
 'missing SOL mark':'The SOL price was missing.',
 'entry exceeds cap':'The opening amount plus fees would exceed the $0.82 limit.'
}[k]||('The check stopped with “'+k+'”.'))
function intro(){
 if(doc.query==='fixture')write('flag','Layout test only')
 write('period','27 Dec · '+doc.through+(doc.through===1?' time pair':' time pairs'))
 write('total',ext.sales+' / '+t.planned)
 let a=100*base.sales/t.planned,b=100*ext.sales/t.planned
 $('circle').style.background='conic-gradient(var(--blue) 0 '+a+'%, var(--mint) '+a+'% '+b+'%, #2a4052 '+b+'% 100%)'
 write('change',t.added===0?'No new prices recovered':t.added+' more '+(t.added===1?'path':'paths')+' priced both ways')
 for(const [name,num] of [['Original bands',base.sales],['Nearby liquidity',ext.sales]]){
  let row=el($('progress'),'div',null,'meter');el(row,'span',name);el(el(row,'i'),'strong').style.width=(100*num/t.planned)+'%';el(row,'b',num+' / '+t.planned)
 }
 write('same', (t.unchanged?('Both calculations returned identical token and sale amounts on '+t.unchanged+' previously priced '+(t.unchanged===1?'path':'paths')+'. '):'No original path had both prices. ')+t.missing+(t.missing===1?' path still lacks':' paths still lack')+' a purchase or sale price.')
 write('shared',t.added?'The new results used '+links.on_paths+' extra steps across the paths. '+links.unique+' had distinct amounts, pools, directions and times. '+links.reused+' were repeated. Shared data limits what we can conclude.':'Getting extra data does not guarantee a price. A missing estimate stays unknown.')
 for(let [i,w]of doc.windows.entries())el($('window'),'option',due[w.open]+' – '+due[w.close]).value=String(i)
 for(const [k,title,detail]of [['gap_only','Empty gaps','The next verified price boundary was farther away. No liquidity change was needed.'],['crossings_only','Crossings','Every extra leg crossed a verified boundary and updated liquidity.'],['both','Both effects','Some legs crossed a boundary. Other legs only needed proof of an empty gap.']]){
   let a=el($('cause'),'article');el(a,'b',t.gains[k]);el(a,'strong',title);el(a,'p',detail)
 }
 const fresh=doc.windows.flatMap(w=>w.rows.filter(r=>r.category==='added'&&r.expanded.cost?.net!=null))
 write('known',ext.net_known+' of '+t.planned+' comparisons could also be priced after the two network allowances. '+ext.positive+' finished above the initial amount. Among recovered paths alone, '+(fresh.length?fresh.filter(r=>f(r.expanded.cost.net)>0).length+' of '+fresh.length+' with known costs finished above it.':'none could be evaluated after fees.'))
 for(let [key,z]of Object.entries(states)){
   let point=el($('proof'),'article')
   el(point,'b',due[key]+' planned · '+clock(key))
   el(point,'p',z.why?why(z.why):'Finalized slot '+z.bank+' · '+z.pools+' of 7 usable pools · '+z.arrays+' of 21 nearby array positions checked.')
 }
 write('timing','Each cell reuses the same opening and closing readings for its time pair. The new prices required '+links.pool_readings+' distinct pool and time combinations with an extended calculation. A checked but unused interval does not count.')
}
function name(r){return r.style==='direct'?'Direct':'Via SOL'}
const key=(r)=>r.asset+'-'+r.style
let filter='all',selected=null,shown=[];
function example(){
 let e=$('explanation');e.replaceChildren()
 for(let b of $('paths').querySelectorAll('button'))b.setAttribute('aria-pressed',String(b.dataset.id===selected))
 const r=shown.find(x=>key(x)===selected)
 if(!r){el(e,'h3','No paths in this filter');el(e,'p','Select All or the other time pair to see the available comparisons.');return}
 el(e,'h3',r.asset+' · '+name(r))
 const baseMissing=!r.baseline.buy.available?r.baseline.buy:r.baseline.sell;
 el(e,'p',baseMissing.available?'The original estimate also priced both exchanges. Every amount matched.':'Original estimate · '+(baseMissing.pool?baseMissing.pool+'. ':'')+why(baseMissing.reason))
 for(const side of ['buy','sell']){
  const op=r.expanded[side],box=el(e,'article')
  el(box,'strong',side==='buy'?'1 · Buy with $0.723662':'2 · Sell that exact lot later')
  for(let leg of op.legs){
   let h=el(box,'div',null,'hop')
   el(h,'b',leg.src+' → '+leg.dst)
   let title=leg.method==='baseline'?'Original band':leg.crossed?leg.crossed+(leg.crossed===1?' crossing':' crossings'):'Empty gap'
   el(h,'i',title,leg.method==='extended'?'new':'')
  }
  if(!op.available){el(box,'p',(op.pool?op.pool+'. ':'')+why(op.reason));continue}
  el(box,'p',(op.atoms/1000000).toFixed(6)+' '+(side==='buy'?r.asset:'USDC')+' received in the model.')
 }
 const c=r.expanded.cost
 if(!c)return
 const bill=el(e,'article',null,'bill')
 for(let [label,v] of [['Before network costs',c.before],['Network allowance',c.fees===null?null:-f(c.fees)],['After network costs',c.net]]){
  el(bill,'span',label);el(bill,'b',cents(v),paint(v))
 }
 if(c.why)el(e,'p',why(c.why))
}
function pick(){
 const win=doc.windows[Number($('window').value)]
 write('time',win.timed?'Actual readings · '+clock(win.open)+' and '+clock(win.close)+' · '+win.seconds+' seconds apart.':'The selected readings do not form a timed pair. The later prices are unavailable.')
 shown=win.rows.filter(r=>filter==='all'||r.category===filter)
 const paths=$('paths');paths.replaceChildren()
 for(let btn of document.querySelectorAll('.filters button'))btn.setAttribute('aria-pressed',String(btn.dataset.key===filter))
 for(let r of shown){
  const b=el(paths,'button',null,'cardRow')
  const head=el(b,'span')
  el(head,'b',r.asset);el(head,'small',name(r))
  el(b,'span',labels[r.category],'tag '+r.category)
  const c=r.expanded.cost
  el(b,'strong',!c?'No price':c.net==null?'Cost unknown':cents(c.net),paint(c?.net))
  b.dataset.id=key(r)
  b.addEventListener('click',()=>{selected=key(r);example()})
 }
 if(!shown.length)el(paths,'p','No matches in this time pair.')
 let current=shown.find(x=>x.category==='added')||shown[0];selected=current?key(current):null;example()
}
intro()
$('window').addEventListener('change',pick)
for(let button of document.querySelectorAll('.filters button'))button.addEventListener('click',()=>{filter=button.dataset.key;pick()})
pick()
