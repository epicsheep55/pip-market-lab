'use strict';
const section=document.getElementById('announce');
function render() {
  const selected=k=>document.querySelector('#'+k+' [aria-pressed=true]');
  const hour=selected('period'), fee=selected('fees');
  const id='p'+hour.value+'f'+fee.value;
  let current;
  for(const panel of document.querySelectorAll('article')){
    panel.hidden=panel.id!==id;
    if(!panel.hidden)current=panel;
    else for(const d of panel.querySelectorAll('details[open]'))d.open=false;
  }
  if(current) section.textContent=hour.textContent+' · '+fee.textContent+' · '+current.dataset.mode;
}
for(const group of document.querySelectorAll('.pills')){
  const items=Array.from(group.querySelectorAll('button'));
  for(const [i,button]of items.entries()){
    button.addEventListener('click',()=>{
      for(const el of items)el.setAttribute('aria-pressed',String(el===button));
      render();
    });
    button.addEventListener('keydown',e=>{
      const next={ArrowLeft:i-1,ArrowRight:i+1,Home:0,End:items.length-1}[e.key];
      if(!Number.isInteger(next))return;
      e.preventDefault();const el=items[(next+items.length)%items.length];
      el.focus();el.click();
    });
  }
}
render();
