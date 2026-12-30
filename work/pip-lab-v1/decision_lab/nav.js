function focusSection(){
 const k=location.hash.slice(1);
 if(k==='sources'){
  $('sources').open=true;
  $('sources').scrollIntoView({block:'start'});
  return;
 }
 const showing=!k?'pools':['pools','hold','rounds','filters'].includes(k)?k:s.tab||'pools';s.tab=showing;
 document.querySelectorAll('.pane').forEach(section=>{section.hidden=section.id!==showing});
 document.querySelectorAll('.choices a').forEach(a=>{
   if(a.hash==='#'+showing)a.setAttribute('aria-current','page');
   else a.removeAttribute('aria-current');
 });
 $('announce').textContent=$(showing).querySelector('h2').textContent;
}
initPool();initLong();initRound();initFilters();
document.querySelectorAll('.choices a').forEach(a=>a.addEventListener('click',event=>{
 if(event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
 event.preventDefault();
 if(location.hash!==a.hash)history.pushState(null,'',a.hash);
 focusSection();
}));
window.addEventListener('popstate',focusSection);
window.addEventListener('hashchange',focusSection);
focusSection();
