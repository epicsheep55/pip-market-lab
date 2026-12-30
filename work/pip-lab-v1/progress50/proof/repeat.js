let repFee='0'
function compareAmount(n){
 n=Number(n);return (n>0?'+':n<0?'−':'')+(Math.abs(n)>=1?money(Math.abs(n)):(Math.abs(n)*100).toFixed(2)+'¢')
}
function smallMonth(s){
 return new Date(s+'-01T00:00:00Z').toLocaleString('en-GB',{month:'short',year:'numeric',timeZone:'UTC'})
}
function amount(id,x,gross=false){
 const item=$(id)
 item.className=tone(x-8);item.textContent=raw(x)
}
function countBar(at,label,n,total,caption){
 if(!total)throw Error('insufficient groups')
 const b=el('div','','counter')
 const ratio=Math.round(1000*n/total)/10
 const h=el('div','','line topline')
 h.append(el('span',label),el('b',n+' / '+total+'  ·  '+ratio+'%',ratio===100?'up':ratio>0?'warn':'down'))
 const track=el('div','','track'),fill=el('div','',n===total?'up':n?'warn':'down')
 fill.style.width=ratio+'%'
 for(const [k,v] of Object.entries({role:'progressbar','aria-valuemin':'0','aria-valuemax':'100','aria-valuenow':ratio,'aria-label':label+' · '+n+' of '+total}))track.setAttribute(k,v)
 track.append(fill);b.append(h,track)
 if(caption)b.append(el('p',caption,'hint'))
 at.append(b)
}
function showMonth(a){
 for(const b of all('[data-month]'))b.setAttribute('aria-pressed',String(b.dataset.month===a.month))
 $('month-detail').replaceChildren()
 row2($('month-detail'),smallMonth(a.month)+' · '+(a.partial?'Partial':'Complete')+' · '+a.sales+(a.sales===1?' sale':' sales'),compareAmount(a.net),tone(Number(a.net)))
}
function showRepeat(){
 $('rep-method').value=name
 $('rep-period').value=period
 $('rep-price').value=repFee
 const c=D.methods[name][period].settings[repFee]
 const record=D.details[name][period][repFee]
 const m=record.monthly
 const full=$('month-rate'), tiles=$('month-tiles')
 full.replaceChildren();tiles.replaceChildren()
 $('allTime').textContent=raw(c.cash)+' left'
 countBar(full,'Months with gains',m.wins,m.count,'All complete months combined  ·  '+compareAmount(m.total))
 const more=m.bestMonth?'The best full month was '+smallMonth(m.bestMonth)+' ('+compareAmount(m.bestNet)+'). Leaving it out would leave '+raw(m.excluding)+' including the partial months.':'No complete month had a gain. All sales together left '+raw(c.cash)+'.'
 $('monthless').textContent=more
 for(const a of m.months){
  const b=el('button','',tone(Number(a.net))+(a.partial?' partial':''))
  b.dataset.month=a.month
  b.setAttribute('aria-label',smallMonth(a.month)+(a.partial?' partial':' complete')+' · '+compareAmount(a.net)+' · '+a.sales+' sold')
  b.append(el('small',smallMonth(a.month)),el('b',compareAmount(a.net)))
  b.addEventListener('click',()=>showMonth(a))
  tiles.append(b)
 }
 showMonth(m.months.find(a=>a.month===m.bestMonth)||m.months.find(a=>!a.partial))
 const h=record.hundred, roll=$('rolling');roll.replaceChildren()
 if(h.count){
   h.outcomes.forEach((row,i)=>{
     countBar(roll,['All sales included','Without best sale','Without best coin'][i],row.positive,h.count,
        'Net range  ·  '+compareAmount(row.worst)+' to '+compareAmount(row.highest))
   })
   $('window-note').textContent='Each group starts one sale later. Remove its own biggest positive sale or coin total separately. Prices and later decisions stay fixed.'
 }else{
   roll.append(el('p','Only '+c.trades+' sales. Another '+(100-c.trades)+' would be needed for a group of 100.','notice'))
   $('window-note').textContent='Too few sales to calculate this percentage.'
 }
 const winner=record.winner
 $('best-return').textContent=winner?compareAmount(winner[2]):'None'
 $('best-return').className=winner?'up':'muted'
 $('best-time').textContent=winner?winner[0]+' on '+dateKey(Date.parse(winner[1])/1000)+'. The rest left '+raw(c.best)+' in the account.':'There were no sales with a positive result.'
 amount('ex-return',c.asset)
 $('ex-info').textContent=c.top?'Take out '+c.top+'’s '+compareAmount(c.contribution)+' net contribution. All the other sales together '+(c.asset>8?'gained ':c.asset<8?'lost ':'broke even')+(c.asset!=8?raw(Math.abs(c.asset-8)):'')+'.':'No coin had positive net proceeds above its purchase costs.'
 $('why-longer').hidden=name!=='continuation'
 if(name==='continuation'){
   const a=D.costDiff[period][repFee],s=$('hold-attribution');s.replaceChildren()
   for(const [key,label] of [['raw','Price moves'],['fees','Fees saved'],['prices','Pricing saved'],['change','Total difference']]){
     part(s,label,compareAmount(a[key]),tone(Number(a[key])))
   }
   const x=D.methods.plurality[period].settings[repFee]
   $('hold-quote').textContent='Holding longer left '+raw(c.cash)+' versus '+raw(x.cash)+' after daily sales. Pricing includes adverse prices and tick rounding. Refund every modeled expense on the same longer trades and the balance would be '+raw(a.free)+'.'
   const container=$('missing-market');container.replaceChildren()
   const exclusions=D.absence[period]?.[repFee]
   if(exclusions){
      container.append(el('h3','If one coin could not be bought','small-title rule-exp'))
      const compact=el('div','','stress')
      for(const [ticker,cash]of Object.entries(exclusions))part(compact,'No '+ticker.replace('+',' + '),raw(cash),tone(cash-8))
      container.append(compact,el('p','Here Pip can choose a different coin from the remaining votes before buying. The last example excludes two coins. Each test starts separately at $8.','hint'))
   }else container.append(el('p','No replacement test for the overlapping restart.','hint'))
 }
}
function repeatSetup(){
 for(const n of variants){const opt=el('option',short(n));opt.value=n;$('rep-method').append(opt)}
 for(const p of dates){const [label,start,end]=D.dates[p],opt=el('option',label+' · '+start+' – '+end);opt.value=p;$('rep-period').append(opt)}
 $('rep-method').addEventListener('change',e=>change(e.target.value,period))
 $('rep-period').addEventListener('change',e=>change(name,e.target.value))
 $('rep-price').addEventListener('change',e=>{repFee=e.target.value;showRepeat()})
}
