'use strict';
const $=id=>document.getElementById(id), put=(id,s)=>$(id).textContent=s;
const data=JSON.parse($('observations').textContent), panels=['quotes','wait','timing','four'];
const num=(x,d=0)=>x.toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d});
const which=x=>x===null||x===undefined?'nada':x>0?'plus':x<0?'minus':'flat';
function signed(x,unit,d=2){
 if(!Number.isFinite(x))return '—';
 const sign=x>0?'+':x<0?'−':'',v=Math.abs(x);
 if(v>0&&v<Math.pow(10,-d))return sign+'<'+num(Math.pow(10,-d),d)+unit;
 return sign+num(v,d)+unit;
}
const cents=n=>signed(n,'¢'),pct=n=>signed(n,'%'),pp=n=>signed(n,' pp'), usd=n=>n==null?'—':num(n/1e6,6)+' USDC';
const label=v=>v===true?'Yes':v===false?'No':'Unknown';
const quality=t=>({failed:'Failed',met:'Met',incomplete:'Incomplete',unresolved:'Unresolved'}[t]||'Unavailable');
const pad=x=>String(x).padStart(2,'0');
function at(t){
 if(t==null)return '—';
 const d=new Date((t+3600*Number($('tz').value))*1000);
 return d.getUTCDate()+' Dec '+pad(d.getUTCHours())+':'+pad(d.getUTCMinutes());
}
const loc=t=>at(t).split(' ').at(-1);
const node=(tag,txt,cl)=>{const e=document.createElement(tag);if(txt!=null)e.textContent=txt;if(cl)e.className=cl;return e};
const link=(href,txt)=>{const el=node('a',txt,'link');el.href=href;return el};
const styleFor=(q,amount)=>[q,amount,which(amount)];
function lines(list,parent=$('details')){
 const dl=node('dl');
 for(const [a,b,c]of list){
  const z=node('div');z.append(node('dt',a),node('dd',b,c));dl.append(z);
 }
 parent.append(dl);
}
function method(...arr){$('method').replaceChildren(...arr.map(t=>node('p',t)))}
function note(t){$('details').append(node('p',t,'callout'))}
function metrics(rows){
 const z=rows.map(([title,amount,why,tone])=>{
  const card=node('div');card.append(node('small',title),node('strong',amount,tone),node('small',why));return card
 });$('numbers').replaceChildren(...z);
}
function explainer(title,t,href,label){
 const p=node('article',null,'panel');p.append(node('h2',title),node('p',t));
 if(href)p.append(link(href,label));$('bottom').append(p);
}
function select(id,title,pairs){
 const wrapper=node('label',title), field=node('select');field.id=id;
 for(const [k,v]of pairs){const op=node('option',v);op.value=k;field.append(op)}
 field.value=String(options[id]);
 field.addEventListener('change',()=>{options[id]=field.value;display(id)});
 wrapper.append(field);$('controls').append(wrapper);
}
function rate(id){
 select(id,'Resale cost',[[20,'0.20% · Study rule'],[0,'0% · No charge'],[50,'0.50% · Higher cost']]);
}
function caption(t){$('controls').append(node('p',t))}
function headline(title,lead){put('title',title);put('lead',lead)}
function reading(s,t){put('reading',s);put('clock',at(t));$('details').replaceChildren()}
function openRow(i){
 chosen[tab]=i;
 for(const [j,b]of Array.from($('plot').children).entries())b.setAttribute('aria-pressed',i===j);
 drawer(i)
}
function bar(v,max,other){
 const band=node('div',null,'band');
 if(Number.isFinite(v)){
  const fill=node('i',null,other?'comp':which(v));
  const w=Math.abs(v)/max*49;
  fill.style.width=v===0?'1px':'max(2px, '+w+'%)';
  fill.style[v<0?'right':'left']='50%';band.append(fill);
 }
 return band;
}
function plot(title,unit,noteText,rows,show,marks,detail){
 put('plotTitle',title);put('unit',unit);put('plotNote',noteText);
 const max=Math.max(.000001,...rows.flatMap(x=>[x.a,x.b]).filter(Number.isFinite).map(Math.abs));
 drawer=detail;
 const nodes=rows.map((r,i)=>{
   const b=node('button',null,'mark');b.type='button';b.value=i;
   const chart=node('span',null,'scale');chart.setAttribute('aria-hidden','true');
   chart.append(bar(r.a,max,false));
   if(marks.length>1)chart.append(bar(r.b,max,true));
   const t=node('span',null,'label');t.append(node('span',pad(i+1),'num'),node('span',r.label));
   const amount=Number.isFinite(r.a)?show(r.a):r.why||'No price';
   b.append(t,chart,node('span',amount,which(r.a)));
   b.setAttribute('aria-label',[i+1,r.label,at(r.stamp),marks[0],amount,marks.length>1?marks[1]+' '+show(r.b):''].join(' '));
   b.addEventListener('click',()=>openRow(i));
   return b;
 });
 $('plot').replaceChildren(...nodes);
 $('key').replaceChildren();
 for(const [j,s]of marks.entries()){
  const em=node('span');em.append(node('i',null,j===0?'split':'comp'),node('span',s));$('key').append(em);
 }
 $('key').append(node('span','Zero at center · Select a row'));
 if(!Number.isInteger(chosen[tab])||chosen[tab]>=rows.length){
  const pos=rows.findIndex(x=>Number.isFinite(x.a));chosen[tab]=Math.max(0,pos);
 }
 if(nodes.length)openRow(chosen[tab]);
 else{$('details').replaceChildren(node('p','No observations in this release.'));put('reading','No data');put('clock','—')}
}
const chosen={},options={tx:'50000',hold:'0',display:'min',list:'majors',deduction:'20',cost:'20',strength:'aligned',scope:'0',filter:'dual'};
let tab='quotes',drawer=()=>{};
