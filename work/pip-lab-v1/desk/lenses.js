  const caps={no_split:'Reinvest everything',immediate:'Split from $8',delayed:'Split after $16',marginal20:'20% of new gains',example_fit:'Match both examples'}
  const capNotes={
   example_fit:'Reinvest through $16. Growth gets 40.48¢ of each new dollar up to $100, then about 5.56¢ per dollar. This reaches $50 at $100 and $100 at $1,000. The last rate continues above $1,000 in this example.',
   immediate:'Growth is the square root of eight times the settled peak in dollars. It rises in dollar terms while its share falls. This rule starts transferring gains immediately.',
   delayed:'Reinvest through $16. Then Growth is the square root of sixteen times the settled peak in dollars. Its share declines as the account grows.',
   marginal20:'Reinvest through $16. For each extra dollar of net profit above $16, keep 20¢ in Growth and protect 80¢.',
   no_split:'Core is always zero. A complete loss in Growth leaves nothing to restart with.'
  }
  const fmt=n=>new Intl.NumberFormat('en-US',{currency:'USD',style:'currency'}).format(n/1e6)
  function intRoot(n){
    let x=n,y=(x+1n)/2n
    while(y<x){x=y;y=(x+n/x)/2n}
    return x
  }
  function amounts(high){
    const h=BigInt(high),u=1000000n,a=16n*u,b=100n*u
    return {
      example_fit:Number(h<=a?h:h<=b?a+(h-a)*17n/42n:50n*u+(h-b)/18n),
      marginal20:Number(h<=a?h:a+(h-a)/5n),
      delayed:Number(h<=a?h:intRoot(a*h)),
      immediate:Number(intRoot(8n*u*h)),
      no_split:high
    }
  }
  function split(){
    const H=Number($('balance').value),rule=$('formula').value
    const drop=Number($('lossPc').value)
    put('pcText',drop+'%')
    for(const t of all('#levels button'))t.setAttribute('aria-pressed',String(H===Number(t.value)))
    put('formulaNote',capNotes[rule])
    if(!Number.isFinite(H)||H<8||H>100000){
      $('pockets').replaceChildren(el('span','Enter $8 to $100,000.'))
      for(const id of ['leftAfter','compareSplit','pctExplainer'])$(id).replaceChildren()
      put('compareTitle','Choose a settled high')
      put('zero','Choose an amount to see the example.')
      $('splitbar').style.visibility='hidden'
      return
    }
    $('splitbar').style.visibility='visible'
    const high=Math.round(H*1e6),cases=amounts(high)
    const g=cases[rule],reserve=high-g,pct=g/high*100
    const bars=all('#splitbar i')
    bars[0].style.width=pct+'%';bars[1].style.width=(100-pct)+'%'
    $('pockets').replaceChildren(cell('Growth ceiling',fmt(g),pct.toFixed(1)+'% of peak'),cell('Core minimum',fmt(reserve),(100-pct).toFixed(1)+'% of peak'))
    const lost=Math.round(g*drop/100),remain=g-lost
    $('leftAfter').replaceChildren(cell('Total remaining',fmt(high-lost),fmt(reserve)+' in Core'),cell('Growth remaining',fmt(remain),(lost>0&&lost*1000<high?'<0.1':(100*lost/high).toFixed(1))+'% total loss'))
    put('zero',drop===100?'The model leaves '+fmt(reserve)+' in Core. The '+fmt(g)+' Growth allocation is gone. '+(reserve===0?'Nothing remains to fund a restart.':'This reserve stays protected.'):'Growth absorbs the '+fmt(lost)+' loss. The locked '+fmt(reserve)+' stays untouched. No additional amount moves into Core until the prior peak is exceeded.')
    put('compareTitle','What you keep at '+fmt(high))
    const band=el('div',undefined,'splitHead')
    band.append(el('span','Rule'),el('span','Growth'),el('span','Core'))
    $('compareSplit').replaceChildren(band)
    for(const [id,size] of Object.entries(cases)){
      const row=el('button',undefined,'splitLine')
      const prog=el('span',undefined,'smallbar')
      const bar=el('i')
      bar.style.width=(100*size/high)+'%';prog.append(bar)
      row.append(el('span',caps[id]),el('b',fmt(size),'pos'),el('b',fmt(high-size),'safe'),prog)
      row.dataset.formula=id
      row.setAttribute('aria-pressed',String(id===rule))
      row.onclick=()=>{
        $('formula').value=id;split()
        $('compareSplit').querySelector('[aria-pressed="true"]').focus({preventScroll:true})
        if(innerWidth<=970)$('formula').scrollIntoView({block:'center'})
      }
      $('compareSplit').append(row)
    }
    put('pctExplainer','At this peak, keeping 20% of new gains after $16 leaves '+fmt(cases.marginal20)+' in Growth. A flat 20% of the whole balance would be '+fmt(high*.2)+'.')
  }
  const testTerms=['100 closes in each period','All three outcomes known','Ahead of cash in both periods','Ahead of holding SOL in both','Positive without the best sale in each','Positive at higher costs in the later period']
  function decision(){
    const valid=data.views[basket+'/validation/standard'][who-1],late=data.views[basket+'/later/standard'][who-1]
    const items=data.screens[basket][who-1]
    $('gateChecks').replaceChildren(...items.map((x,i)=>{
      const row=el('div',undefined,'whyLine')
      const term=i===0?testTerms[i]+' ('+valid.n+' and '+late.n+')':testTerms[i]
      row.append(el('span',term),el('b',x===true?'Passed':x===false?'Failed':'Unknown',x===true?'pos':x===false?'neg':'pending'))
      return row
    }))
  }
  function overall(){
    const row=(label,a,b,tag=false)=>{
      const t=el('div',undefined,tag?'allRules head':'allRules')
      t.append(el('span',label),el('b',a),el('b',b))
      return t
    }
    const counts=(basket,i)=>data.screens[basket].filter(r=>r[i]===true).length+' / 12'
    $('gateCount').replaceChildren(row('Requirement','Broad','Solana',true),...testTerms.map((s,i)=>row(s,counts('majors',i),counts('solana',i))))
  }
  let set96='all',fee96='standard'
  const complement96=()=>set96==='all'?'omit_ZEC':'all'
  const book96=(g=set96,f=fee96)=>data.longer[g+'/'+f]
  function timePlot(){
    const q=book96(),other=book96(complement96()),log=q.positions
    const k=Number($('point96').value),trade=k?log[k-1]:null
    const bal=trade?trade[1]:initial
    const start=Date.UTC(2024,7,1)/1000,end=Date.UTC(2026,7,1)/1000
    const cut=k===log.length?end:trade?trade[0]:start
    const G=$('plot96'),w=G.clientWidth||580,h=G.clientHeight||250,base=h-27,pad=51
    const union=[initial,...log.map(t=>t[1]),...other.positions.map(t=>t[1])]
    const lo=Math.floor(Math.min(...union)/2e5)*2e5-1e5,hi=Math.ceil(Math.max(...union)/2e5)*2e5+1e5
    const x=t=>pad+(w-pad-9)*(t-start)/(end-start),y=m=>9+(base-9)*(hi-m)/(hi-lo)
    let result=''
    for(let n=0;n<5;n++){
      const level=lo+(hi-lo)*n/4
      result+='<path d="M'+pad+' '+y(level)+' H'+(w-9)+'" stroke="#23313c"/><text fill="#acbdce" x="0" y="'+(y(level)+4)+'">'+money(level)+'</text>'
    }
    const steps=w<470?2:4
    for(let n=0;n<=steps;n++){
      const v=Date.UTC(2024,7+n*(24/steps),1)/1000
      result+='<text fill="#9fb0bf" x="'+x(v)+'" y="'+(h-4)+'" text-anchor="'+(n===0?'start':n===steps?'end':'middle')+'">'+month(v-(n===steps?60:0))+'</text>'
    }
    result+='<path d="M'+pad+' '+y(initial)+'H'+(w-9)+'" fill="none" stroke="#a1b4c5" stroke-dasharray="4 5"/>'
    function line(series,ink,px){
      let d='M'+pad+' '+y(initial)
      for(const [date,cash]of series){
        if(date>cut)break
        d+='H'+x(date).toFixed(2)+'V'+y(cash).toFixed(2)
      }
      return '<path fill="none" stroke-width="'+px+'" stroke="'+ink+'" d="'+d+'H'+x(cut)+'"/>'
    }
    result+=line(other.positions,'#8dbbff',1.5)+line(log,'#5be1b0',2.35)
    result+='<circle cx="'+x(cut)+'" cy="'+y(bal)+'" r="4.5" fill="#5be1b0" stroke="#142c27" stroke-width="2"/>'
    G.innerHTML=result
    put('closeAt',k===log.length?'Simulated closing balance':'Settled after '+k+' of '+log.length+' trades')
    put('equity96',money(bal))
    put('net96',plus(bal-initial));$('net96').className=style(bal-initial)
    put('comp96',set96==='all'?'No ZEC':'All seven')
    const stamp=trade?'Sale '+k+' / '+log.length+' · '+cal(trade[0])+' · '+coin(trade[2])+' · '+plus(trade[3])+' · '+(trade[4]==='stop'?'Stop':'Time limit'):'August 1, 2024 · Both begin with $8.'
    put('stamp96',stamp)
    $('point96').setAttribute('aria-valuetext',stamp)
    G.setAttribute('aria-label',stamp+' Balance '+money(bal))
    $('final96').disabled=k===log.length
  }
  function longDetail(){
    const q=book96(),n=q.positions.length
    const bar=(title,value,label=plus(value),cls=style(value))=>{
      const r=el('div',undefined,'whyLine')
      r.append(el('span',title),el('b',label,cls));return r
    }
    const track=$('point96')
    track.max=n;track.value=n
    for(const k of all('[data-fee]'))k.setAttribute('aria-pressed',String(k.dataset.fee===fee96))
    for(const k of all('[data-set]'))k.setAttribute('aria-pressed',String(k.dataset.set===set96))
    const small=q.positions.filter(t=>t[5]<620000).length
    const v=data.views['majors/later/'+fee96][9]
    put('fees96','Full period · '+(v.bps/100).toFixed(2)+'% and $'+(v.fee/1e6).toFixed(v.fee===310?5:4)+' each way. '+(small?small+' purchases below 62¢ as the balance fell.':'62¢ per purchase.'))
    $('numbers96').replaceChildren(cell('Sales',n,q.win+' profitable'),cell('Peak decline',money(q.dd),'Settled only'),
      cell('Worst 6 months',plus(q.worst),'Rolling windows',style(q.worst)),cell('One SOL trade',plus(q.sol),'62¢ buy and hold',style(q.sol)))
    const vals=[['Lower fees','lower'],['Standard fees','standard'],['Higher fees','stress']]
    $('cause96').replaceChildren(...vals.map(([t,id])=>{
      const q=book96(set96,id).net
      const item=bar(t,q,money(initial+q))
      if(id===fee96)item.classList.add('selected96')
      return item
    }),bar(set96==='all'?'Re-run without ZEC':'Re-run with ZEC',book96(complement96()).net,money(initial+book96(complement96()).net)),bar('Stay in cash',0,'$8.00'))
    const spread=book96('all').net-book96('omit_ZEC').net
    put('delta96','At these fees, excluding ZEC leaves '+money(Math.abs(spread))+(spread>=0?' less.':' more.')+' The asset with the highest net result was '+q.best.slice(0,-4)+'.')
    const biggest=Math.max(1,...Object.values(q.by_asset).map(Math.abs))
    $('asset96').replaceChildren(...Object.entries(q.by_asset).sort((a,b)=>b[1]-a[1]).map(([sym,v])=>{
      const row=bar(sym.slice(0,-4),v)
      const meter=el('span',undefined,'contribution')
      const line=el('i',undefined,style(v))
      line.style.width=(Math.abs(v)*50/biggest)+'%'
      meter.append(line)
      row.insertBefore(meter,row.lastChild)
      return row
    }))
    $('info96').replaceChildren(bar('Closed positions',0,n),bar('Separate price histories',0,q.separate),
      bar('Losing six-month spans',0,q.negative+' of '+q.aligned),
      bar('Net without best sale',q.minus1),bar('Net without best two sales',q.minus2))
    timePlot()
  }
  function extras(){
    for(const [h,map]of data.levels){
      const v=amounts(h)
      for(const [key,val]of Object.entries(map))if(v[key]!==val)throw Error('Allocation mismatch')
    }
    $('formula').onchange=split
    $('lossPc').oninput=split
    $('point96').oninput=timePlot
    $('final96').onclick=()=>{$('point96').value=$('point96').max;timePlot()}
    for(const b of all('[data-fee]'))b.onclick=()=>{fee96=b.dataset.fee;longDetail()}
    for(const b of all('[data-set]'))b.onclick=()=>{set96=b.dataset.set;longDetail()}
    longDetail()
    overall()
  }