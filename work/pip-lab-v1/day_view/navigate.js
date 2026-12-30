const tabs={decisions:'Votes',lots:'Follow-up',sizes:'Size',costs:'Setup costs',sources:'Sources'}
function change(id,focus=false){
 if(!(Object.hasOwn(tabs,id)))id='decisions'
 for(const k of Object.keys(tabs)){
  const button=el('go-'+k),on=k===id
  button.setAttribute('aria-selected',String(on))
  button.tabIndex=on?0:-1
  el(k).hidden=!on
 }
 if(focus)el('go-'+id).focus({preventScroll:true})
 document.title='Pip • '+tabs[id]+' · '+(D.n===5?'First edition':'Day review')
}
function start(){
 const full=D.n===10
 const live=D.mode==='published'
 el('test').hidden=live
 txt('edition',live?(full?'Day 01':'First edition'):'Test data')
 txt('scope',full?'Day 01 · 27–28 Dec 2026':'Midday check · 27–28 Dec 2026')
 txt('today',full?'Through 23:00 UTC':'Through 12:00 UTC')
 txt('archive',live?'Saved report':'Fixture')
 const keys=Object.keys(tabs)
 put('pages',keys.map(id=>'<button type="button" role="tab" id="go-'+id+'" aria-controls="'+id+'">'+tabs[id]+'</button>').join(''))
 for(const [i,id]of keys.entries()){
  const b=el('go-'+id)
  b.addEventListener('click',()=>change(id))
  b.addEventListener('keydown',e=>{
   if(!['Home','End','ArrowLeft','ArrowRight'].includes(e.key))return
   e.preventDefault()
   change(keys[e.key==='Home'?0:e.key==='End'?keys.length-1:(keys.length+i+(e.key==='ArrowRight'?1:-1))%keys.length],true)
  })
 }
 decisions();lots();sizes();costView();sources()
 change(location.hash.slice(1))
 window.addEventListener('hashchange',()=>change(location.hash.slice(1)))
 document.documentElement.dataset.ready='yes'
}
start()
