"use strict";
const choices = Array.from(document.querySelectorAll(".pick"));
function show(button){
  choices.forEach(option=>{
    const current = button === option;
    option.setAttribute("aria-pressed",String(current));
    document.getElementById(option.getAttribute("aria-controls")).hidden = !current;
  });
}
choices.forEach((button,position)=>{
  button.addEventListener("click",()=>show(button));
  button.addEventListener("keydown",e=>{
    const step = e.key==="ArrowRight" ? 1 : e.key==="ArrowLeft" ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    const next = choices[(position+step+choices.length)%choices.length];
    show(next);
    next.focus();
  });
});
for (const row of document.querySelectorAll(".summary")){
  const toggle = row.querySelector("[data-row]");
  const details = document.getElementById(toggle.dataset.row);
  row.addEventListener("click",()=>{
    details.hidden = !details.hidden;
    toggle.setAttribute("aria-expanded",String(!details.hidden));
    toggle.querySelector("span").textContent = details.hidden ? "+" : "−";
    toggle.setAttribute("aria-label",toggle.getAttribute("aria-label").replace(/^(Show|Hide)/,details.hidden ? "Show":"Hide"));
  });
}
document.getElementById("print").addEventListener("click",()=>window.print());
