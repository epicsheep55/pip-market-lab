'use strict'
;(() => {
  const by = id => document.getElementById(id)
  const data = JSON.parse(by('prices').textContent)
  const count = data.count, total = data.pairs.length
  const perPage = 8
  let idx = 0, page = 0
  const pretty = k => ({ai:'AI',defi:'DeFi',memes:'Meme coins'}[k] || k.charAt(0).toUpperCase()+k.slice(1))
  const markets = Object.keys(data.groups).sort((a,b)=>pretty(a).localeCompare(pretty(b),'en'))
  const display = s => s.slice(0,-4)+' / '+s.slice(-4)
  const number = (x,unit='%') => {
    if (x === null) return '—'
    const n = Math.abs(x)
    return (x > 0 ? '+' : x < 0 ? '−' : '')+
      (n > 0 && n < 0.00005 ? '<0.0001' : n.toFixed(n > 0 && n < 0.005 ? 4 : 2))+unit
  }
  const gap = x => number(x,' pp')
  const color = x => x > 0 ? 'positive' : x < 0 ? 'negative' : 'flat'
  const el = (name,txt,cls) => {
    const e = document.createElement(name)
    if(txt!==undefined) e.textContent = txt
    if(cls) e.className = cls
    return e
  }
  const put = (key,txt) => {by(key).textContent = txt}
  const value = (key,x,isGap=false) => {
    put(key,isGap?gap(x):number(x))
    by(key).className=color(x)
  }
  const trace = (label,stat,unit) => {
    const node=el('section')
    node.append(el('span',label),el('b',number(stat,unit),color(stat)))
    return node
  }
  function overview() {
    const {leads,controls,delta,fee,high,low,equal,groups} = data.rates[idx]
    value('gainers',leads.mean)
    value('peers',controls.mean)
    value('advantage',delta.mean,true)
    put('up',count ? leads.positive+' of '+count+' beat cash' : 'No complete pair')
    put('other',count ? controls.positive+' of '+count+' beat cash' : 'No complete pair')
    put('beat',count ? delta.positive+(delta.positive===1?' gainer win · ':' gainer wins · ')+delta.flat+(delta.flat===1?' tie':' ties') : 'Unavailable')
    let msg='No complete pair was priced. There is no result for the comparison.'
    if(count) {
      const cash = leads.mean > 0 ? 'beat cash' : leads.mean < 0 ? 'lost money' : 'broke even'
      const lead = delta.mean > 0 ? 'finished ahead of their peers' : delta.mean < 0 ? 'trailed their peers' : 'tied their peers'
      msg = 'On average, the matched gainers '+cash+' and '+lead+'.'
    }
    put('headline',msg)
    put('support',count+' of '+total+' pairs priced · '+(total-count)+' incomplete · '+
        (fee/100).toFixed(2)+'% sale cost. Returns include the bid–ask spread. A gap of 1 pp is one percentage point.')
    by('stress').replaceChildren(trace('Median gap',delta.median,' pp'),
      trace('Without the largest gap',delta.trim,' pp'),trace('Each priced category weighted equally',equal,' pp'))
    const describe = (n,d,name) => d.n ? d.n+' of '+n+' '+name+' priced, averaging '+number(d.mean) : 'No prices for the '+n+' '+name
    put('unpaired','Looking at all '+data.total+' markets, including those without a match, we have '+data.priced+
      ' final quotes. '+describe(data.higher,high,'gainers')+'. '+describe(data.total-data.higher,low,'other markets')+'.')
    const largest=Math.max(0.000001,...Object.values(groups).map(g=>Math.abs(g.mean)))
    by('bars').replaceChildren(...markets.map(k=>{
      const block=el('div',undefined,'bline'),title=el('div'),track=el('div',undefined,'track')
      const n=groups[k]?.n||0, v=groups[k]?.mean??null
      title.append(el('b',pretty(k)),el('small',n+' of '+data.groups[k]+' priced'))
      track.setAttribute('aria-hidden','true')
      if(v!==null && v!==0){
        const bar=el('i',undefined,v<0?'left':'right')
        bar.style.width=(Math.abs(v)/largest*50)+'%'
        bar.style[v>0?'left':'right']='50%'
        track.append(bar)
      }
      block.append(title,track,el('span',gap(v),color(v)))
      return block
    }))
    by('named').replaceChildren(...data.watch.map(row=>{
      const a=el('article')
      a.append(el('h3',display(row.symbol)))
      for(const [label,x] of [['First day · midpoint',row.move],['Fresh purchase · next day',row.outcomes[idx]]]){
        const r=el('div',undefined,'flex')
        r.append(el('span',label),el('b',number(x),color(x)))
        a.append(r)
      }
      a.append(el('small',(row.matched?'Matched':'Outside the paired average')+(row.outcomes[idx]===null?' · No final quote':'')))
      return a
    }))
  }
  function pairTable() {
    const category=by('team').value, cover=by('coverage').value
    const key=by('filter').value.replace(/[\s/]+/g,'').toUpperCase()
    const rows=data.pairs.filter(p=>{
      if(category && p.team!==category) return false
      if(!p.first.includes(key)&&!p.peer.includes(key)) return false
      const v=p.values[idx][0]
      return cover==='all'||(cover==='paired'&&p.ready)||(cover==='missing'&&!p.ready)||
        (cover==='up'&&v>0)||(cover==='down'&&v<0)
    })
    const n=rows.length
    page=Math.max(0,Math.min(page,Math.ceil(n/perPage)-1))
    const first=page*perPage, end=Math.min(n,first+perPage)
    by('pairBody').replaceChildren(...rows.slice(first,end).map(p=>{
      const line=el('div',undefined,'pairRow'),[x,y,d]=p.values[idx]
      for(const [s,z,prior,who] of [[p.first,x,p.prior,'Gainer'],[p.peer,y,p.other,'Peer']]){
        const cell=el('div')
        cell.append(el('b',display(s)),el('span',number(z),color(z)),
          el('small',who+' · First day '+number(prior)+' · '+pretty(p.team)))
        line.append(cell)
      }
      line.append(el('strong',p.ready?gap(d):'Missing price',color(d)))
      return line
    }))
    if(!n) by('pairBody').append(el('p','No pairs match these filters.'))
    put('count',n?(first+1)+'–'+end+' of '+n+' pairs':'0 pairs')
    by('prev').disabled=page===0
    by('next').disabled=end===n
  }
  function pilots() {
    const names={first:'After one day',hold:'After two days',fresh:'New purchase',change:'Extra day'}
    for(const [key,label] of Object.entries(names).slice(0,3)){
      const d=data.summary[key],a=el('article')
      a.append(el('span',label),el('b',number(d.mean),color(d.mean)),
        el('small',d.n?d.up+' of '+d.n+' beat cash':'No final price'))
      by('pilotScores').append(a)
    }
    const head=el('div',undefined,'pilotRow pilotHeader')
    for(const name of ['Pair',...Object.values(names)]) head.append(el('div',name))
    by('pilotRows').append(head)
    for(const v of data.selected){
      const row=el('div',undefined,'pilotRow')
      row.append(el('div',display(v.symbol)))
      for(const [k,label] of Object.entries(names)){
        const item=el('div'),x=v[k]
        item.append(el('small',label),el('span',k==='change'?gap(x):number(x),color(x)))
        row.append(item)
      }
      by('pilotRows').append(row)
    }
    const d=data.summary.change
    put('pilotNote',d.n?'The averages use '+d.n+' of the eight original picks. Holding until day two changed the original return by '+
      gap(d.mean)+' on average. '+d.up+' did better by waiting.':'We cannot compare both days. The available first-day figures are shown individually.')
  }
  function timing(){
    for(const key of ['screen','pilot']){
      const x=data.time[key]
      const fmt=s=>s.replace('T',' ').slice(0,19)+' UTC'
      const age=x.age?' · Time between quotes '+(x.age[0]/3600).toFixed(3)+'–'+(x.age[1]/3600).toFixed(3)+' hours':' · No usable quotes'
      by('clocks').append(el('p',(key==='screen'?'326 markets':'Earlier eight')+' · '+x.status+
        ' · Previous receipt '+fmt(x.previous)+(x.last?' · Last response '+fmt(x.last):'')+age))
    }
  }
  function refresh(){page=0;pairTable()}
  const choices=[...document.querySelectorAll('[data-choice]')]
  choices.forEach(b=>b.addEventListener('click',()=>{
    idx=Number(b.dataset.choice)
    for(const c of choices) c.setAttribute('aria-pressed',String(c===b))
    overview()
    pairTable()
  }))
  for(const m of markets){
    const opt=el('option',pretty(m))
    opt.value=m
    by('team').append(opt)
  }
  for(const k of ['team','coverage'])by(k).addEventListener('change',refresh)
  by('filter').addEventListener('input',refresh)
  by('reset').addEventListener('click',()=>{
    by('team').value=by('filter').value=''
    by('coverage').value='all'
    refresh()
  })
  for(const [id,step] of [['prev',-1],['next',1]]){
    by(id).addEventListener('click',()=>{
      page+=step
      pairTable()
      if(by('pairBody').getBoundingClientRect().top<0)by('pairBody').scrollIntoView()
    })
  }
  overview()
  pilots()
  timing()
  pairTable()
})()
