function catalog(){
 $('catalog').innerHTML=model.routes.map(([title,items],k)=>`<article class="panel"><div class="overline">0${k+1} / Resources</div><h2>${title}</h2><div class="list">${items.map(([url,name,body])=>`<a href="${url}" class="row"><div>${name}<span>${body}</span></div><b aria-hidden="true">↗</b></a>`).join('')}</div></article>`).join('')
}
function page(){
 const link=location.hash.slice(1)
 const active=['results','reserve','notebook'].includes(link)?link:'results'
 for(const t of ['results','reserve','notebook'])$(t).hidden=active!==t
 for(const a of all('nav a'))if(a.hash==='#'+active)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current')
 if(active==='results')draw(current)
 if(link!=='main')window.scrollTo(0,0)
}
$('study').onchange=()=>loadMarket($('markets').value)
$('markets').onchange=()=>selectRows()
$('rule').onchange=()=>show(cohort.find(v=>v.key===$('rule').value))
$('point').oninput=()=>draw(current)
$('tick').oninput=fee
$('openRef').onclick=()=>{$('study').value='2';loadMarket('majors');focusResult()}
$('chart').addEventListener('click',e=>{
 if(!current.ledger.length)return
 const a=$('chart').getBoundingClientRect()
 const f=(e.clientX-a.x-6)/(a.width-69)
 $('point').value=String(Math.max(1,Math.min(current.sales,Math.round(current.sales*f))))
 draw(current)
})
let raf
window.addEventListener('resize',()=>{cancelAnimationFrame(raf);raf=requestAnimationFrame(()=>{if(!$('results').hidden)draw(current)})})
window.addEventListener('hashchange',page)
overview();fee();loadMarket('majors');prepareCore();catalog();page()
