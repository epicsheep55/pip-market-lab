const sample={sample:'later',costs:'standard'};
const tickets={free:'No fees',standard:'0.20% plus $0.0031 per side',lower:'0.10% plus $0.00031 per side',higher:'0.50% plus $0.0062 per side'};
const trialMoney=n=>(n<0?'−':n>0?'+':'')+fmt(BigInt(Math.abs(n))*(Q/1000000n));
function drawTrial(){
 const r=sampleRecords[sample.sample+'/'+sample.costs];
 const names=sample.sample==='later'?['Feb','Mar','Apr','May','Jun','Jul']:['Aug','Sep','Oct','Nov','Dec','Jan'];
 const maximum=Math.max(...r.months.map(Math.abs));
 const months=r.months.map((v,i)=>'<div class="month"><strong>'+names[i]+'</strong><div aria-hidden="true" class="line"><i class="'+(v>0?'pos':'neg')+'" style="width:'+Math.abs(v/maximum*49.8).toFixed(3)+'%"></i></div><span class="'+(v>0?'up':'down')+'">'+trialMoney(v)+'</span></div>').join('');
 const prompt=trialMoney(r.net)+' total after '+r.negative_months+' losing month'+(r.negative_months===1?'':'s');
 $('trialResults').innerHTML='<p class="label">'+tickets[sample.costs]+' · Simulated change in six months</p>'+
   group([stat('62¢ per purchase',trialMoney(r.idle),'Most cash stays idle','idle'),stat('$3,100 per purchase',trialMoney(r.net),'Each order uses 7.75% of $40,000','scaled')])+
   '<div class="comparison"><div><p class="label">By sale month · $3,100 purchases</p><div class="months">'+months+'</div></div><div><p class="label">How sensitive was the result?</p>'+
   list([['Without the best sale',trialMoney(r.no_sale_net)],['Without the best month',trialMoney(r.no_month_net)],['Losing months',r.negative_months+' of 6'],['Months over $400',r.above_fixed+' of 6'],['Buy and hold $3,100 in SOL',trialMoney(r.sol)]])+'</div></div>'+
   call('Omitting a sale or a month leaves every other selection unchanged. When charged, fixed fees take a smaller share of larger purchases. We assume no extra price impact. The graph fits each example separately.');
 $('trialAlert').textContent=prompt;
}
function selectors(id,pairs){
 const nodes=$(id);
 for(const [value,label] of pairs){
  const button=document.createElement('button');
  button.textContent=label;
  button.type='button';
  button.dataset.value=value;
  button.setAttribute('aria-pressed',String(sample[id]===value));
  button.addEventListener('click',()=>{
   sample[id]=value;
   for(const b of nodes.children)b.setAttribute('aria-pressed',String(b===button));
   drawTrial();
  });
  nodes.appendChild(button);
 }
}
selectors('sample',[['validation','Aug ’25 – Jan ’26'],['later','Feb – Jul ’26']]);
selectors('costs',[['free','No fees'],['lower','Lower'],['standard','Standard'],['higher','Higher']]);
$('reset').addEventListener('click',()=>{
 $('sample').querySelector('[data-value="later"]').click();
 $('costs').querySelector('[data-value="standard"]').click();
});
drawTrial();
