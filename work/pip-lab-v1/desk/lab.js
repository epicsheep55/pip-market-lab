'use strict'
;(()=>{
  const $=id=>document.getElementById(id), all=s=>Array.from(document.querySelectorAll(s))
  const put=(id,value)=>{$(id).textContent=value}
  const data=JSON.parse($('data').textContent)
  const initial=8000000, day=86400
  const reasons=[
    'Looks for a coin that gained over both the last day and the last six hours.',
    'Looks for a recent drop and a one-hour rebound within a rising week.',
    'Looks for a price above its prior 24-hour high while trading activity picks up.',
    'Uses buying pressure from exchange trades. It cannot identify large wallet owners.',
    'Chooses a rising established asset in the basket using the past week and day.',
    'Looks for doubled trading activity with a modest price rise. Token age is unknown.',
    'Checks a rising moving average crossover with a moderate momentum reading.',
    'Looks for a rebound during fear. Uses the prior day’s Bitcoin mood from Alternative.me.',
    'Checks for unusually weak prices relative to the last 24 hours.',
    'Holds a coin with positive three-day and weekly momentum for up to four days.',
    'Follows momentum when most coins rise and looks for rebounds when most fall.',
    'Seeks a quiet spell followed by a breakout with higher activity and buying pressure.'
  ]
  let basket='majors',period='later',cost='standard',who=10,page=0,frame=0
  const key=()=>[basket,period,cost].join('/')
  const series=()=>data.views[key()]
  const sel=()=>series()[who-1]
  const style=x=>x===null?'pending':x>0?'pos':x<0?'neg':''
  function money(x,sign=false,precision=2){
    if(x===null)return 'Open'
    const n=Math.abs(x)
    if(sign&&n>0&&n<10000)return (x>0?'+':'−')+(n<50?'<0.01':(n/1e4).toFixed(2))+'¢'
    return (x<0?'−':x>0&&sign?'+':'')+'$'+(n/1e6).toFixed(precision)
  }
  const plus=x=>money(x,true)
  const coin=x=>x.slice(0,-4)+' / '+x.slice(-4)
  const cal=(t,flag=false)=>new Date(t*1000).toISOString().slice(0,flag?16:10).replace('T',' ')
  const month=t=>new Date(t*1000).toLocaleDateString('en-US',{month:'short',year:'2-digit',timeZone:'UTC'})
  const el=(tag,txt,cl)=>{const x=document.createElement(tag);if(txt!==undefined)x.textContent=txt;if(cl)x.className=cl;return x}
  const cell=(label,note,extra,cl='')=>{
    const c=el('div',undefined,'cell')
    c.append(el('span',label),el('b',note,cl))
    if(extra)c.append(el('small',extra))
    return c
  }
  function phaseNames(){
    $('phase').replaceChildren()
    for(const [s,label]of [['later','Later'],['validation','Validation'],['explore','Initial']]){
      const q=data.views[basket+'/'+s+'/standard'][0]
      const v=el('option',label+' · '+month(q.from)+' – '+month(q.until-1))
      v.value=s;$('phase').append(v)
    }
    $('phase').value=period
  }
  const selectButtons=()=>all('#rank button')
  function ranking(){
    const sorted=series().slice().sort((a,b)=>(b.net??-Infinity)-(a.net??-Infinity)||a.id-b.id)
    $('rank').replaceChildren(...sorted.map((v,i)=>{
      const button=el('button',undefined,'choice'),name=el('span')
      const place=v.net===null?'—':String(i+1).padStart(2,'0')
      name.append(el('i',place),el('span',v.title))
      button.append(name,el('span',v.n),el('b',plus(v.net),style(v.net)))
      button.setAttribute('aria-pressed',String(v.id===who))
      button.setAttribute('aria-label',v.title+', '+v.n+' closes, '+(v.net===null?'unresolved':plus(v.net)))
      button.dataset.rule=String(v.id)
      button.onclick=()=>{
        who=v.id
        selectButtons().forEach(t=>t.setAttribute('aria-pressed',String(t===button)))
        detail()
        if(innerWidth<=970)$('detail').scrollIntoView({block:'start'})
      }
      return button
    }))
    const priced=sorted.filter(v=>v.net!==null)
    put('subset',priced.filter(v=>v.net>0).length+' ahead of cash · '+priced.filter(v=>v.net<0).length+' behind · '+(12-priced.length)+' open')
  }

  function graph(){
    const G=$('graph'),c=sel(),line=data.hold[key()],cut=Number($('slider').value)/1000
    const to=Math.round(c.from+(c.until-1-c.from)*cut)
    const valid=c.trades.filter(t=>t[3]<=to),count=valid.length
    const gap=c.unresolved?.unknown&&c.unresolved.unknown<=to
    const net=count?valid[count-1][7]-initial:0
    const w=G.clientWidth||650,h=G.clientHeight||205,pad=48,r=w-9,base=h-25
    const points= c.trades.map(t=>[t[3],t[7]-initial])
    const values=[0,...line.map(t=>t[1]),...points.map(t=>t[1])]
    const delta=Math.max(.08,(Math.max(...values)-Math.min(...values))/1e6)
    const lo=Math.floor(20*(Math.min(...values)/1e6-.085*delta))/20
    const hi=Math.ceil(20*(Math.max(...values)/1e6+.085*delta))/20
    const x=t=>pad+(t-c.from)/(c.until-c.from)*(r-pad)
    const y=q=>10+(base-10)*(hi-q/1e6)/(hi-lo)
    const f=n=>n.toFixed(2)
    const path=(d,ink,size,dash='')=>'<path fill="none" d="'+d+'" stroke="'+ink+'" stroke-linecap="round" stroke-linejoin="round" stroke-width="'+size+'" stroke-dasharray="'+dash+'"/>'
    const lastT=gap?c.unresolved.unknown:to
    const active=x(lastT)
    let a='<defs><linearGradient id="area" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#48e2b4" stop-opacity=".2"/><stop offset="1" stop-color="#48e2b4" stop-opacity="0"/></linearGradient></defs>'
    for(let i=0;i<5;i++){
      const level=(lo+(hi-lo)*i/4),height=y(level*1e6)
      a+=path('M'+pad+' '+height+'H'+r,'#25343f',1)
      a+='<text x="0" y="'+(height+4)+'" fill="#9eb1c3">$'+f(8+level)+'</text>'
    }
    const labels=w<415?3:5
    for(let i=0;i<labels;i++){
      const v=c.from+(c.until-1-c.from)*i/(labels-1)
      a+='<text x="'+x(v)+'" text-anchor="'+(i===0?'start':i===labels-1?'end':'middle')+'" y="'+(h-4)+'" fill="#96aabb">'+month(v)+'</text>'
    }
    a+=path('M'+pad+' '+y(0)+'H'+r,'#9aaebe',1.2,'3 5')
    let d='M'+pad+' '+y(0)
    for(const [i,z]of line){if(i>to)break;d+='L'+f(x(i))+' '+f(y(z))}
    a+=path(d,'#87b8ff',1.45)
    d='M'+pad+' '+y(0)
    for(const t of valid)d+='H'+f(x(t[3]))+'V'+f(y(t[7]-initial))
    d+='H'+active
    a+='<path d="'+d+'V'+base+'H'+pad+'Z" fill="url(#area)"/>'+path(d,'#5be1b0',2.25)
    if(cut<1||gap)a+=path('M'+active+' 8V'+base,gap?'#ffcc86':'#92aebf',1,'4 4')
    a+='<circle r="4.5" fill="'+(gap?'#ffcc86':'#68ebb9')+'" stroke="#102422" stroke-width="2" cx="'+active+'" cy="'+y(net)+'"/>'
    G.innerHTML=a
    put('cur',cal(to))
    $('slider').setAttribute('aria-valuetext',cal(to))
    put('totalLabel',gap?'Last settled · exit missing':cut<1?'Simulated · settled':'Simulated · closing balance')
    put('equity',money(initial+net))
    put('net',gap?'Open':plus(net))
    $('net').className=gap?'pending':style(net)
    put('snapshot',gap?'Missing exit for '+coin(c.unresolved.asset)+' at '+cal(c.unresolved.unknown,true)+' UTC. Final value unknown.':
        count+' of '+c.n+' positions closed · '+(count?'Last sale estimate '+coin(valid[count-1][1])+' '+plus(valid[count-1][6]):'Waiting for the first sale'))
    G.setAttribute('aria-label',cal(to)+', '+$('totalLabel').textContent+' '+money(initial+net)+', '+count+' simulated exits')
    $('end').disabled=cut===1
  }

  function stop(){
    cancelAnimationFrame(frame);frame=0;put('play','▶ Replay')
    $('play').setAttribute('aria-label','Play replay')
  }
  function end(){stop();$('slider').value=1000;graph()}
  function play(){
    if(frame){stop();return}
    const input=$('slider')
    if(input.value==='1000')input.value=0
    const start=performance.now()-Number(input.value)*12
    put('play','Ⅱ Pause');$('play').setAttribute('aria-label','Pause replay')
    function step(time){
      input.value=Math.min(1000,Math.max(0,Math.round((time-start)/12)))
      graph()
      if(input.value!=='1000')frame=requestAnimationFrame(step)
      else stop()
    }
    frame=requestAnimationFrame(step)
  }
  function diagnosis(c){
    const a=c.audit
    if(c.net===null)return 'A price went missing after entry. The last settled balance excludes the unresolved position. This path cannot qualify.'
    if(!c.n)return 'No position closed. There is no completed return to evaluate.'
    if(c.id===10&&basket==='majors'&&period==='later'&&cost==='standard')
      return 'One rule beat cash. Higher costs turn it into a 6¢ loss. Leaving out ZEC turns it into a 10¢ loss. Only 36 of the required 100 trades closed.'
    if(c.net<0){
      if(c.net+c.cost_total>0)return 'Modeled trading costs used up the gross gain. The result against cash was '+plus(c.net)+'.'
      return 'This path lost money even before the modeled charges. '+(a.stop||0)+' positions triggered the price stop.'
    }
    if(c.without_best!==null&&c.without_best<=0)return 'The gain disappears when the largest winning trade is subtracted. One strong result carried the rest of the test.'
    if(c.n<100)return 'Only '+c.n+' trades closed. We need at least 100 and fresh price evidence before considering this rule for a pilot.'
    return 'One set of assumptions is insufficient. This rule failed at least one of the historical checks across the later periods, including sensitivity to costs.'
  }
  function detail(){
    const c=sel()
    put('rankNum','Strategy ID · '+String(who).padStart(2,'0'))
    put('ruleTitle',c.title)
    put('horizon',c.hours+'h maximum')
    put('logic',reasons[who-1])
    if(who===8){
      const ref=el('a',' Source ↗')
      ref.href='https://alternative.me/crypto/fear-and-greed-index/'
      $('logic').append(ref)
    }
    $('stats').replaceChildren(
      cell('Trades closed',c.n,c.wins+' profitable'),
      cell('Modeled costs',money(c.cost_total),'Both directions'),
      cell('Peak decline',money(c.draw),'Settled only'),
      cell('Hold SOL',plus(c.hold_sol),'Net change',style(c.hold_sol)))
    put('outcome',diagnosis(c))
    put('access',basket==='majors'?'Ticket up to 62¢ · Below the $5 market minimum used in this study.':'Ticket up to 62¢ · These exchange prices cannot confirm a Jupiter round trip.')
    put('cost','Full period · '+(c.bps/100).toFixed(2)+'% + $'+(c.fee/1e6).toFixed(c.fee===310?5:4)+' each way. No account deposits or failed order costs included.')
    page=0
    decision();end();ledger()
  }
  function ledger(){
    const q=sel(),items=q.trades.slice().reverse(),len=items.length
    const start=page*6,finish=Math.min(start+6,len)
    put('ledgerNote',q.title+' · Full period · '+(q.audit.signals||0)+' signals including '+(q.audit.overlap||0)+' during occupied slots. One position at a time. Newest first.')
    $('ledger').replaceChildren(...items.slice(start,finish).map(v=>{
      const tr=el('tr')
      for(const [i,txt] of [coin(v[1]),cal(v[2],true),cal(v[3],true),v[4]==='time'?'Time limit':'Price stop',money(v[5]),plus(v[6]),money(v[7])].entries()){
        const c=el('td',txt,i===5?style(v[6]):'')
        if(i===5)c.title=(v[6]/1e6).toFixed(6)+' USD'
        tr.append(c)
      }
      return tr
    }))
    put('pages',len?start+1+'–'+finish+' of '+len+' closed trades':'No closed trades')
    $('prev').disabled=finish===len
    $('next').disabled=start===0
  }

  /* extra views */
  function setup(){
    const labels={early_cash:'Split early',delay_cash:'Split at $16',legacy_cap:'Original cap',unsplit:'No split'}
    $('policyRows').replaceChildren(...data.core.map(q=>{
      const tr=el('tr')
      for(const s of [labels[q.policy],q.growth_sales,money(q.swept),q.max_drawdown_pct.toFixed(2)+'%',money(q.final_mark),q.drop===null?'—':money(q.drop)])tr.append(el('td',s))
      return tr
    }))
    for(const h of [8,16,100,1000,10000,100000]){
      const b=el('button','$'+h.toLocaleString('en-US'))
      b.value=h;b.onclick=()=>{$('balance').value=h;split()}
      $('levels').append(b)
    }
    $('balance').oninput=split
    split()
    $('facts').replaceChildren(cell('Standard cost exits',data.closed.toLocaleString('en-US'),'Across all periods and baskets'),
      cell('Paths checked',216,'12 strategies × 18 conditions'),
      cell('Unresolved',data.unknown,'Stopped after a missing price'),cell('Orders placed',0,'Research only'))
    put('hash',data.receipt)
  }
  function nav(){
    stop()
    const dest=['reserve','proof','results','endurance'].includes(location.hash.slice(1))?location.hash.slice(1):'results'
    for(const view of ['reserve','proof','results','endurance'])$(view).hidden=dest!==view
    for(const a of all('nav a')){
      if(a.hash==='#'+dest)a.setAttribute('aria-current','page')
      else a.removeAttribute('aria-current')
    }
    if(dest==='results')graph()
    if(dest==='endurance')timePlot()
    window.scrollTo(0,0)
  }
  $('group').onchange=()=>{basket=$('group').value;phaseNames();ranking();detail()}
  $('phase').onchange=()=>{period=$('phase').value;ranking();detail()}
  for(const b of all('[data-cost]'))b.onclick=()=>{
    cost=b.dataset.cost
    for(const k of all('[data-cost]'))k.setAttribute('aria-pressed',String(b===k))
    ranking();detail()
  }
  $('slider').oninput=()=>{stop();graph()}
  $('play').onclick=play
  $('end').onclick=end
  $('prev').onclick=()=>{page++;ledger()}
  $('next').onclick=()=>{page--;ledger()}
  window.addEventListener('hashchange',nav)
  window.addEventListener('resize',()=>{if(!$('results').hidden)graph();if(!$('endurance').hidden)timePlot()})
  $('group').value=basket
  phaseNames();ranking();detail();setup();extras();nav()
})()
