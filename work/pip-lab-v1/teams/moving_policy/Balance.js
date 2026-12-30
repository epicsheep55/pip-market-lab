"use strict";
const endButtons=Array.from(document.querySelectorAll("[data-end]"));
const rateButtons=Array.from(document.querySelectorAll("[data-rate]"));
const cases=Array.from(document.querySelectorAll(".case"));
let currentEnd="year";
let currentRate="standard";
function selectCase(end,rate){
  const selected=cases.find(c=>c.dataset.window===end && c.dataset.cost===rate);
  if(!selected)return;
  currentEnd=end;
  currentRate=rate;
  for(const c of cases)c.hidden=(c!==selected);
  for(const b of endButtons)b.setAttribute("aria-pressed",String(b.dataset.end===end));
  for(const b of rateButtons)b.setAttribute("aria-pressed",String(b.dataset.rate===rate));
  const title=selected.getAttribute("aria-label");
  document.getElementById("status").textContent=title+". Settled balance "+selected.querySelector(".headline b").textContent+".";
  document.title="Pip 206 · "+title;
}
function route(){
  const query=location.hash.slice(1).split("-");
  selectCase(query[0],query[1]);
}
for(const buttons of [endButtons,rateButtons]){
  buttons.forEach((button,index)=>{
    button.addEventListener("click",()=>{
      const h=button.dataset.end||currentEnd;
      const r=button.dataset.rate||currentRate;
      selectCase(h,r);
      if(location.hash!=="#"+h+"-"+r)location.hash=h+"-"+r;
    });
    button.addEventListener("keydown",e=>{
      if(e.key!=="ArrowRight" && e.key!=="ArrowLeft")return;
      e.preventDefault();
      const position=(index+(e.key==="ArrowRight"?1:-1)+buttons.length)%buttons.length;
      buttons[position].click();
      buttons[position].focus();
    });
  });
}
window.addEventListener("hashchange",route);
for(const panel of cases){
  const control=panel.querySelector(".toggle-all");
  const rows=Array.from(panel.querySelectorAll(".month-row"));
  const activate=(row,state)=>{
    const button=row.querySelector("button");
    const detail=document.getElementById(button.getAttribute("aria-controls"));
    detail.hidden=!state;
    button.setAttribute("aria-expanded",String(state));
    button.querySelector("span").textContent=state?"−":"+";
    row.classList.toggle("active",state);
  };
  const allOpen=()=>rows.every(row=>row.classList.contains("active"));
  function sync(){control.textContent=allOpen()?"Close all":"Expand all"}
  control.addEventListener("click",()=>{
    const status=!allOpen();
    rows.forEach(row=>activate(row,status));
    sync();
  });
  rows.forEach(row=>{
    row.addEventListener("click",()=>{
      activate(row,!row.classList.contains("active"));
      sync();
    });
  });
}
route();
document.getElementById("print").addEventListener("click",()=>window.print());
