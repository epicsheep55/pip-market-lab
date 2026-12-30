'use strict'
function estimate(planned, setup, bp) {
  const bytes = {none:0, target:298, tracker:516, bridge:591, both:809}
  if (!Number.isSafeInteger(bp) || bp < -1500 || bp > 2500 ||
      ![420000,620000,820000].includes(planned) || typeof setup !== 'string' ||
      !Object.prototype.hasOwnProperty.call(bytes, setup)) throw new RangeError('Example unavailable')
  // One unit below is half a microdollar. Principal and sale use whole microdollars.
  const setup2 = bytes[setup]*309
  const p = Math.min(planned, Math.floor((1640000-6000-setup2)/2))
  if (p < 420000 || 194*p <= 85*(2*p+6000+setup2)+600000 || 5*p < 600000) {
    return {blocked:true,setup2}
  }
  const sale = Math.floor(p*(10000+bp)/10000)
  const change2 = 2*(sale-p)
  const net2 = change2-setup2-12000
  const minbp = Math.ceil((Math.floor((setup2+12000)/2)+1)*10000/p)
  if ((bp>=minbp)!==(net2>0) || minbp<0 || minbp>2500) throw new Error('Check failed')
  return {blocked:false,p,change2,setup2,net2,minbp}
}
;(() => {
  const q=id=>document.getElementById(id)
  const write=(name,val)=>{q(name).textContent=val}
  const set=(name,val)=>{q(name).style.setProperty('--value',val+'%')}
  function decimal(n,digits,minimum=0) {
    const str=String(Math.abs(n)).padStart(digits+1,'0')
    const fraction=str.slice(-digits).replace(/0+$/,'').padEnd(minimum,'0')
    return str.slice(0,-digits)+(fraction?'.'+fraction:'')
  }
  const signed=n=>n<0?'−':n>0?'+':''
  const percent=n=>signed(n)+decimal(n,2,2)+'%'
  const cents=(n,show=false)=>(show?signed(n):'')+decimal(n*5,5)+'¢'
  const dollar=n=>'$'+decimal(n*5,7,2)
  const pos=bp=>(bp+1500)/40
  function paint(){
    const bp=Number(q('move').value)
    const amount=Number(document.querySelector('input[name="size"]:checked').value)
    const result=estimate(amount,q('setup').value,bp)
    write('percent',percent(bp))
    q('move').setAttribute('aria-valuetext',percent(bp))
    set('move',pos(bp))
    for(const el of document.querySelectorAll('[data-bp]')) el.setAttribute('aria-pressed',String(Number(el.dataset.bp)===bp))
    write('reserve',result.setup2 ? cents(result.setup2)+' assumed deposit if opened.' : 'No cash locked for new accounts.')
    q('ready').hidden=result.blocked
    q('compare').hidden=result.blocked
    for(const [id,diff] of [['before',-1],['first',0]]){
      const el=q(id)
      const n=result.blocked?null:result.minbp+diff
      el.textContent=result.blocked?'':percent(n)
      el.setAttribute('aria-pressed',String(n!==null&&bp===n))
      if(n===null)delete el.dataset.move
      else el.dataset.move=String(n)
    }
    q('blocked').hidden=!result.blocked
    if(result.blocked){
      q('announce').dataset.tone='wait'
      write('net','No purchase')
      write('why','This example fails the opening checks before the price move matters.')
      for(const id of ['principal','gross','cost','balance','mark','minimum']) write(id,'')
      q('chart').setAttribute('aria-label','No result for this setup')
      return
    }
    const {p,change2,net2,setup2,minbp}=result
    const tone=net2<0?'loss':net2===0?'even':'gain'
    q('announce').dataset.tone=tone
    write('net',cents(net2,true))
    const text=net2>0?'The move covers the example costs.':
      net2===0?'The sale exactly covers the example costs.':
      change2>0?'The token gained value, but the gain didn’t cover costs.':
      change2===0?'The price stayed flat. Costs reduce the cash left.':
      'The price fell. Costs add to the loss.'
    write('why',text)
    write('mark',percent(bp))
    write('minimum',percent(minbp))
    write('principal',cents(p*2))
    write('gross',cents(change2,true))
    write('cost',cents(-setup2,true))
    write('balance',dollar(16560000+net2))
    q('chart').setAttribute('aria-label','Price move '+percent(bp)+'. First gain at '+percent(minbp)+'.')
    q('fill').style.left=pos(Math.min(0,bp))+'%'
    q('fill').style.width=(Math.abs(bp)/40)+'%'
    q('fill').style.backgroundColor=bp<0?'var(--red)':'var(--sky)'
    q('edge').style.left=pos(minbp)+'%'
  }
  q('reset').addEventListener('click',()=>{
    document.querySelector('[name="size"][value="820000"]').checked=true
    q('move').value='70'
    q('setup').value='none'
    paint()
  })
  q('back').addEventListener('click',()=>{
    q('setup').value='none'
    paint()
    q('setup').focus()
  })
  for(const id of ['before','first'])q(id).addEventListener('click',()=>{
    if(q('compare').hidden||!q(id).dataset.move)return
    q('move').value=q(id).dataset.move
    paint()
  })
  q('tool').addEventListener('input',paint)
  q('tool').addEventListener('change',paint)
  for(const el of document.querySelectorAll('[data-bp]')){
    el.addEventListener('click',()=>{q('move').value=el.dataset.bp;paint()})
  }
  addEventListener('pageshow',paint)
  paint()
  q('tool').hidden=false
})()
