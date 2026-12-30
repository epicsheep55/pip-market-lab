const $=id=>document.getElementById(id);
const dollars=(micros,p=2)=>micros===null?'Unknown':(micros<0?'−':'')+'$'+(Math.abs(micros)/1e6).toFixed(p);
const cents=v=>v+'¢';
const num=v=>Number(v).toLocaleString('en-US');
const pct=n=>(Math.round((n+Number.EPSILON)*100)/100).toFixed(2)+'%';
const state={days:3,cost:'standard',method:'growth',market:'majors',when:'later'};
const periods={majors:{validation:'Aug 2025 – Jan 2026',later:'Feb – Jul 2026'},solana:{validation:'Dec 2025 – May 2026',later:'Jun – Nov 2026'}};
function buttons(id,opts,callback){
 const group=$(id);
 for(const [value,label] of opts){
  const b=document.createElement('button');
  b.type='button';b.textContent=label;b.dataset.choice=String(value);b.setAttribute('aria-pressed',String(state[id]===value));
  b.addEventListener('click',()=>{
    state[id]=value;
    for(const item of group.children)item.setAttribute('aria-pressed',String(item===b));
    callback();
  });
  group.append(b);
 }
}
function order(){
 const n=Number($('stake').value);
 const price=dollars((800+n)*10000);
 $('unit').textContent=cents(n);
 $('stake').setAttribute('aria-valuetext',n+' cents invested out of eight dollars');
 $('overall').textContent='A '+pct(n/8)+' gain on the whole account';
 $('outcome').textContent=price;
 $('extra').style.width=(n/16)+'%';
 const required=(80000/n).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
 $('meaning').textContent='To reach $16 in one trade, the '+n+'¢ purchase would need to gain about '+required+'%.';
 $('moneyLive').textContent=price+' after selling. '+$('meaning').textContent;
}
function clock(){
 const v=100*Math.expm1(Math.log(2)/state.days);
 $('daily').textContent='≈ '+pct(v);
 $('pace').textContent='Reinvested each day for '+state.days+' days';
 $('dayLive').textContent='About '+pct(v)+' a day for '+state.days+' days.';
}
function examples(){
 $('steady').innerHTML=[1,2,5].map(v=>{
   const days=Math.ceil(365.2425*Math.log(2)/(12*Math.log1p(v/100)));
   return '<div><dt>'+v+'% net per month</dt><dd>'+num(days)+' days</dd></div>';
 }).join('');
}
function paint(){
 const entry=records.tests[state.market+'|'+state.method+'|'+state.when];
 const name=records.names[state.method],growth=state.method==='growth';
 const moment=n=>new Date(n*1000).toLocaleDateString('en-GB',{timeZone:'UTC',day:'numeric',month:'short',year:'numeric'});
 const color=n=>n==null?'gold':n>8000000?'teal':n<8000000?'rose':'light';
 const field=(a,b,c,d='light')=>'<div><span>'+a+'</span><strong class="'+d+'">'+b+'</strong><span>'+c+'</span></div>';
 const prefix=entry.end===null;
 $('strategy').textContent=name;
 $('date').textContent=periods[state.market][state.when]+' · UTC';
 $('metrics').innerHTML=field(prefix?'Known high before gap':'Highest settled value',dollars(entry.peak,4),moment(entry.peak_time),color(entry.peak))+
  field('Ending value',dollars(entry.end,4),prefix?'Unpriced history':num(entry.n)+' priced sales',color(entry.end))+
  field('Hold SOL',dollars(entry.hold_sol,4),'One 62¢ purchase',color(entry.hold_sol));
 const rows=[['Cash',8000000],['High',entry.peak],['End',entry.end]];
 const max=Math.max(16000000,entry.peak);
 $('comparison').innerHTML='<div class="axis"><span>$0</span><span>$8</span><span>$16 goal</span></div>'+rows.map(([label,v])=>
  '<div class="rail"><span>'+label+'</span><div class="track">'+(v==null?'<span class="hole">No closing value</span>':'<i class="'+color(v)+'" style="width:'+100*v/max+'%"></i>')+'</div></div>').join('');
 const issues=entry.canceled?' One purchase was canceled because the opening price was missing.':'';
 const status=entry.doubled?'The first observed doubling occurred '+moment(entry.doubled)+'.':prefix?'We cannot tell how the incomplete history would have ended. '+num(entry.n)+' sales had a price.':'The account never reached $16 on a completed sale.';
 const desc=growth?'The monthly rule follows earlier settled results and sizes each new trade from the remaining balance.':'The original rule uses its own scheduled decisions.';
 $('message').textContent=desc+' '+status+issues;
 $('historyLive').textContent=name+', '+$('date').textContent+'. Highest observed '+dollars(entry.peak,4)+'. End '+dollars(entry.end,4)+'. '+status;
}
function historyPanel(){
 const a=Object.values(records.tests),unknown=a.filter(t=>t.end===null).length;
 const names=Object.entries(records.names);
 const best=Object.entries(records.tests).sort(([,l],[,r])=>r.peak-l.peak)[0];
 const [basket,method,period]=best[0].split('|');
 $('count').textContent='The highest settled value observed was '+dollars(best[1].peak,4)+' in '+records.names[method]+' on the '+(basket==='majors'?'broad':'Solana')+' basket. Of '+a.length+' overlapping simulations, '+(a.length-unknown)+' had a final value and '+unknown+' were incomplete. '+(a.some(v=>v.doubled)?'See each result separately.':'No observed sale took the balance to $16.');
 $('method').append(new Option('Monthly selection','growth'));
 for(const [id,label]of names)if(id!=='growth')$('method').append(new Option(label,id));
 $('method').addEventListener('change',()=>{state.method=$('method').value;paint()});
 buttons('when',[['validation','Earlier'],['later','Later']],paint);
 buttons('market',[['majors','Broad'],['solana','Solana']],paint);
 paint();
}
$('stake').addEventListener('input',order);
buttons('days',[3,7,30,90,365].map(v=>[v,String(v)]),clock);
order();clock();examples();historyPanel();
