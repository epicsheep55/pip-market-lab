'use strict'
const $=id=>document.getElementById(id), d=JSON.parse($('input').textContent)
const comma=v=>v.toLocaleString('en-US',{maximumFractionDigits:0})
const pct=v=>v==null?'Unknown':v.toFixed(2)+'%'
function el(tag,text,cls){
 const v=document.createElement(tag)
 if(text!==undefined)v.textContent=text
 if(cls)v.className=cls
 return v
}
function table(headers,records){
 const tab=el('table'),header=el('thead'),titles=el('tr'),body=el('tbody')
 for(const h of headers)titles.append(el('th',h))
 header.append(titles)
 for(const r of records){
  const tr=el('tr')
  r.forEach((v,i)=>{const td=el('td',v);td.dataset.label=headers[i];tr.append(td)})
  body.append(tr)
 }
 tab.append(header,body)
 return tab
}
function view(key){
 for(const button of document.querySelectorAll('button[data-set]'))button.setAttribute('aria-pressed',button.dataset.set===key?'true':'false')
 const group=d.pools.filter(r=>r.pair.startsWith(key+'-')),sample=group[0]
 $('detail').replaceChildren(table(['Pair','Pool type','Listed TVL','Identity','Lock reported'],group.map(r=>[r.pair.replace('-',' / '),r.type,'$'+comma(r.tvl),r.matched?'Checked':'Unresolved',pct(r.lock)])))
 $('limits').replaceChildren()
 for(const [label,n,hint,cls]of [
  ['Largest holder',pct(sample.one),'Limit 10%','loss'],
  ['Top ten holders',pct(sample.ten),'Limit 40%','loss'],
  ['Identity checked',group.filter(x=>x.matched).length+' / '+group.length,'Pool and vaults',''],
  ['Lock evidence','0 / '+group.length,'Minimum 99%','yellow']]){
   const tile=el('div',undefined,'tile');tile.append(el('span',label),el('strong',n,cls),el('small',hint))
   $('limits').append(tile)
 }
 $('explain').textContent=key+' exceeded both concentration limits.'+(key==='RAY'?' It also failed the current provider risk screen.':'')+' Missing data and measured values below 99% both leave the lock requirement unmet.'
}
function historyView(){
 const b=d.counts[$('ago').value]
 $('ceiling').textContent=comma(b.one_per_batch)+' of '+comma(b.full_batches)+' scans'
 $('bound').textContent=comma(b.repeat_rows)+' repeat reviews. At most '+comma(b.one_per_batch)+' review slots were worth checking for possible alternatives. The actual number available could be zero.'
 $('measure').style.width=100*b.one_per_batch/b.full_batches+'%'
}
$('high').replaceChildren(table(['Review UTC','Token','Votes','Decision'],d.high.map(row=>[row.when.slice(11,19),row.label,row.yes+'/12',row.answer])))
for(const bt of document.querySelectorAll('button[data-set]'))bt.onclick=()=>view(bt.dataset.set)
$('ago').onchange=historyView
view('RAY');historyView()
