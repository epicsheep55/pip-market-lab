'use strict'
const $=id=>document.getElementById(id),d=JSON.parse($('data').textContent)
const tag=(name,value,cls='')=>{const el=document.createElement(name);el.textContent=value;el.className=cls;return el}
const number=(x,p=2)=>Math.abs(x).toLocaleString('en-US',{minimumFractionDigits:p,maximumFractionDigits:p})
const signed=(x,p=2,s='%')=>!Number.isFinite(x)?'—':(x===0?'':x>0?'+':'−')+(Math.abs(x)>0&&Math.abs(x)<10**(-p)?'<'+number(10**(-p),p):number(x,p))+s
const style=x=>x>0?'pos':x<0?'neg':'neutral'
const field=(name,value,cls='')=>{const el=tag('div','');el.append(tag('small',name),tag('b',value,cls));return el}
const metric=(name,value,detail,shade='')=>{const el=tag('div','');el.append(tag('small',name),tag('strong',value,shade),tag('small',detail));$('stats').append(el)}
const dt=t=>new Date(t*1000).toISOString().slice(0,10)
let coin='TAO',chosen=[],days=[]
function showDay(){
 const i=Number($('day').value),p=$('receipt')
 p.replaceChildren()
 $('back').disabled=i<=0;$('next').disabled=i>=days.length-1
 const r=days[i]
 if(!r){p.append(tag('p','No picks here. Choose another market.'));return}
 const m=$('model').value,z=r.returns[m],f=tag('div','','fields')
 f.append(field('Prior 24 hours',signed(r.prior),style(r.prior)),field('19:00 open',r.start+' USDT'),
          field(m!=='clock'&&r.stop!==null?'Stressed sale':'Scheduled sale',(m!=='clock'?r.sell:r.end)+' USDT'),
          field('After costs',signed(z,3),style(z)))
 p.append(f)
 const label=r.stop===null?'The stress threshold was never reached during the holding hours.':m==='clock'?'This view ignores the early stop.':'The stop example uses the low of holding hour '+(r.stop+1)+'.'
 p.append(tag('p',label+' The strongest previous mover was '+r.unrestricted+'. Its change after costs was '+signed(r.control[m],3)+'.'))
}
function selectCoin(s){
 coin=s
 for(const el of $('choices').children)el.setAttribute('aria-pressed',el.dataset.name===s?'true':'false')
 const r=d.cases[$('model').value][+$('offset').value].coins[s]
 $('focusCoin').textContent=r.picked?s+' had a median change of '+signed(r.median,3)+'. '+(r.picked>1?'Without its best day, the mean was '+signed(r.less_best,3)+'.':'At least two picks are needed to drop one.'):'No dates selected for '+s+'.'
 $('assetHeading').textContent=s+' · Each selected date'
 days=chosen.filter(r=>r.pick===coin)
 $('day').replaceChildren(...days.map((r,i)=>{const el=tag('option',dt(r.t));el.value=i;return el}))
 $('day').disabled=!days.length
 showDay()
}
function draw(){
 const k=$('model').value,a=+$('offset').value
 const old=days[Number($('day').value)]?.t
 const x=d.cases[k][a],p=x.all
 chosen=d.rows.filter(r=>r.set===a)
 $('deck').textContent='At a 0.20% cost with the stop, the gain disappeared on alternate dates. In this view, the seven conditions selected a coin on '+p.picked+' of '+p.scheduled+' dates. It averaged '+signed(p.mean,3)+' after costs. Picking the strongest prior mover on those same dates averaged '+signed(p.strongest,3)+'.'
 $('stats').replaceChildren()
 metric('Mean per pick',signed(p.mean,3),signed(p.cents,3,'¢')+' on 62¢',style(p.mean))
 metric('Gains after costs',p.positive+' / '+p.picked,'Median '+signed(p.median,3))
 metric('Without best day',signed(p.less_best,3),'Mean of '+(p.picked-1)+' remaining',style(p.less_best))
 metric('Days in cash',String(p.scheduled-p.picked),'No pick on these dates')
 $('exitPolicy').textContent=k==='clock'?'All picks use a scheduled sale after 24 hours.':(p.stopped===1?'1 pick reached':p.stopped+' picks reached')+' the 15% stop. The example uses the low of the first hour that reached it.'
 $('comparison').replaceChildren()
 const list=[['Seven conditions',p.mean],['Strongest previous move',p.strongest],['Other six, equal weight',p.peers],['Cash at par',0]]
 const span=Math.max(.001,...list.map(i=>Math.abs(i[1])))
 for(const [label,v] of list){
  const line=tag('div','','tag')
  line.append(tag('span',label),tag('b',signed(v,3),style(v)))
  const track=tag('div','','track'),bar=tag('i','',style(v))
  const w=Math.abs(v)*50/span
  bar.style.width=w+'%';bar.style.left=(v>=0?50:50-w)+'%'
  track.setAttribute('aria-hidden','true');track.append(bar);$('comparison').append(line,track)
 }
 $('paired').textContent='The two rules picked different coins on '+p.different+' dates. On those dates the screened choices '+(p.filtered_when_different<0?'trailed':'led')+' by '+number(p.filtered_when_different,3)+' percentage points on average.'
 const h=d.explore[k][a]
 $('leave').textContent='After removing the '+h.drops+' dates when ZEC led the prior rise, the simpler rule averaged '+signed(h.control,3)+' and the screened picks averaged '+signed(h.filtered,3)+' across '+h.other+' dates. This is a follow-up check.'
 $('halves').replaceChildren()
 for(const [i,b]of x.halves.entries()){
  const v=tag('div','','tag')
  v.append(tag('span',i?'Aug 2025 – Jul 2026':'Aug 2024 – Jul 2025'),tag('b',signed(b.mean,3)+' · '+b.picked+' picks',style(b.mean)))
  $('halves').append(v)
 }
 const omitted=Object.entries(x.omitted).sort((a,b)=>a[1]-b[1])
 $('omit').textContent='Remove each calendar quarter in turn. The lowest remaining mean was '+signed(omitted[0][1],3)+' without '+omitted[0][0]+'. The highest was '+signed(omitted.at(-1)[1],3)+'.'
 $('choices').replaceChildren()
 for(const name of d.coins){
  const c=x.coins[name],el=tag('button','')
  el.type='button';el.dataset.name=name;el.setAttribute('aria-controls','focusCoin receipt')
  el.append(tag('strong',name),tag('span',c.positive+' / '+c.picked),tag('span',signed(c.mean,3),style(c.mean)))
  el.onclick=()=>selectCoin(name);$('choices').append(el)
 }
 selectCoin(coin)
 const pos=days.findIndex(r=>r.t===old)
 if(pos>0){$('day').selectedIndex=pos;showDay()}
}
for(const [key,label]of Object.entries({coverage:'Enough picks in both years',halves:'Profitable and ahead in both years',stress:'Positive with a 0.50% charge',best:'Positive without the best day',quarters:'Positive after omitting any one quarter',alternate:'Profitable and ahead on alternate dates'})){
 const v=tag('div',''),yes=d.tests[key]
 v.append(tag('span',label),tag('b',yes?'Met':'Missed',yes?'pos':'neg'))
 $('tests').append(v)
}
$('readout').textContent=Object.values(d.tests).filter(Boolean).length+' of 6 tests passed. Changing the first date by one day changed the average from '+signed(d.cases['20'][0].all.mean,3)+' to '+signed(d.cases['20'][1].all.mean,3)+' after a 0.20% cost. This does not justify a live trade.'
$('offset').onchange=draw;$('model').onchange=draw;$('day').onchange=showDay
$('reset').onclick=()=>{$('model').value='20';$('offset').value='0';coin='TAO';days=[];draw()}
$('back').onclick=()=>{$('day').selectedIndex-=1;showDay()}
$('next').onclick=()=>{$('day').selectedIndex+=1;showDay()}
draw()
