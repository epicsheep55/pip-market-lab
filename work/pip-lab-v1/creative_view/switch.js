'use strict';
const result=@@DATA@@;
const el=id=>document.getElementById(id);
const text=(id,v)=>el(id).textContent=v;
const titles={Keep:'Keep',Replace:'Replace',Reset:'Reset',Hold:'Hold three',BTC:'Hold BTC'};
const explanations={
 Keep:['Keep winners until their rank slips','Consider the strongest three coins on Mondays. Keep each holding while its four-week return stays positive and it ranks in the top five.'],
 Replace:['Keep only the top three','Sell any holding outside the three leaders or with a flat or negative four-week return. Keep other positions without paying for a new buy.'],
 Reset:['Start again every eligible Monday','Sell every holding first. If the entry conditions still pass, the rule may immediately buy the same asset again. This illustrates the cost of trading frequently.'],
 Hold:['Hold the same three assets','Invest 62¢ each in BTC, ETH and BNB on the first Monday and leave the rest in cash. Close the three at the final daily price. There is no early stop.'],
 BTC:['Hold the entire comparison amount in BTC','Invest $1.86 once on the first Monday. Close at the end with no early stop. This comparison exceeds the individual order limit and cannot be a Pip order.']
};
let period='later',cost='standard',mode='Keep',index=0,data,other,otherKey,scale;
const money=(n,p=4)=>(n<0?'−':'')+'$'+(Math.abs(n)/1e6).toFixed(p);
const sign=(n,p=4)=>(n>0?'+':'')+money(n,p);
const tone=n=>n>0?'pos':n<0?'neg':'neutral';
const cash=8e6;
const dayMs=864e5;
const stamp=(t,mini=false)=>new Intl.DateTimeFormat('en-GB',mini?{month:'short',year:'2-digit',timeZone:'UTC'}:{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'}).format(t);
const at=i=>Date.parse(data.first+'T00:00:00Z')+i*dayMs;
const marked=(id,n,p=4)=>{text(id,sign(n,p));el(id).className=tone(n)};
const all=sel=>[...document.querySelectorAll(sel)];
el('choose').innerHTML=Object.entries(titles).map(([m,t])=>'<button type="button" data-mode="'+m+'"><b>'+t+'</b><span></span></button>').join('');
all('[data-window]').forEach(b=>b.onclick=()=>{period=b.dataset.window;render()});
all('[data-cost]').forEach(b=>b.onclick=()=>{cost=b.dataset.cost;render()});
all('[data-mode]').forEach(b=>b.onclick=()=>{mode=b.dataset.mode;render()});
function render(){
 const sheet=result[period][cost],alternate=result[period][cost==='standard'?'stress':'standard'][mode];
 const later=period==='later',high=cost==='stress',active=!['Hold','BTC'].includes(mode);
 data=sheet[mode];otherKey=active?'Hold':'Keep';other=sheet[otherKey];index=data.ys.length-1;
 for(const [key,value]of Object.entries({window:period,cost,mode})){
   for(const btn of all('[data-'+key+']'))btn.setAttribute('aria-pressed',String(btn.dataset[key]===value));
 }
 for(const btn of all('[data-mode]')){
   const info=sheet[btn.dataset.mode],v=btn.querySelector('span');
   v.textContent=money(info.final,Math.abs(info.net)<10000?4:2);v.className=tone(info.net);
   btn.setAttribute('aria-label',titles[btn.dataset.mode]+', ending balance '+money(info.final,6));
 }
 text('lead',titles[mode]+' · final cash');
 text('balance',money(data.final));text('sales',String(data.sales));el('sales').nextElementSibling.textContent=data.sales===1?'closed sale':'closed sales';
 text('change',sign(data.net)+' ('+(data.net>0?'+':data.net<0?'−':'')+(Math.abs(data.net)*100/cash).toFixed(2)+'%)');
 el('change').className=tone(data.net);
 text('priceHint',(high?'0.50% + $0.0062':'0.20% + $0.0031')+' on each buy and sale');
 text('mainKey',titles[mode]);text('otherKey',titles[otherKey]);
 text('tag',active?'Research only':'Holding comparison');
 let lead='';const spread=data.final-other.final;
 if(!active)lead=spread>0?'Holding finished ahead of Keep.':'Keep finished ahead of holding.';
 else if(data.net>0&&data.without_best<=0)lead='One sale made the difference.';
 else if(data.net<0&&data.rejected)lead='Some buys no longer fit.';
 else if(data.net<0)lead='Costs used up the gain.';
 else lead=spread<0?'Holding three earned more.':'The strategy beat holding three.';
 text('insight',lead);
 let detail=spread<0?titles[otherKey]+' finished '+money(-spread)+' ahead.':titles[mode]+' finished '+money(spread)+' ahead of '+titles[otherKey]+'.';
 if(active&&data.rejected)detail+=' The first blocked buy was '+stamp(Date.parse(data.firstBlocked+'T00:00:00Z'))+'.';
 else detail+=' The largest sale gain came from '+data.topName+' at '+sign(data.top)+'.';
 if(mode==='Keep'&&later&&high)detail+=' The $6.201707 balance fell below the $6.324 needed under the 10% rule.';
 text('reason',detail);
 marked('gain',data.gross,6);marked('costs',-data.fees,6);marked('net',data.net,6);
 text('win',data.wins+' of '+data.sales);text('drawdown','−'+data.drawdown_pct.toFixed(2)+'%');
 text('declines',data.rejected?data.rejected+' on '+data.blocks+' dates':'0');
 marked('without',data.without_best,6);
 text('what',explanations[mode][0]);
 const common=active?' New 62¢ buys require six rising coins. Up to three positions can be open. Each has a 15% price stop and must fit within 10% of the settled account including fixed charges.':'';
 text('method',explanations[mode][1]+common);
 text('evidence',data.sales+(data.sales===1?' sale from ':' sales from ')+data.held+' entry '+(data.held===1?'date':'dates')+'. '+(high?'Standard':'Higher')+' costs left '+money(alternate.final)+' after '+alternate.sales+(alternate.sales===1?' sale.':' sales.')+' The best-sale check subtracts that sale’s net gain without choosing replacements.');
 const options=['Fixed 62¢','Fixed 42¢','Flexible 42–62¢'];
 el('sizes').innerHTML=sheet.amount.map((x,i)=>'<div><span>'+options[i]+'</span><small>'+x.sales+' sales · '+x.drawdown.toFixed(2)+'% drawdown</small><b class="'+tone(x.final-cash)+'">'+money(x.final)+'</b></div>').join('');
 text('sizing',later&&high?'Six smaller buys unlocked further trades. The flexible account still lost money and suffered the largest drawdown.':'The flexible rule could afford every 62¢ entry. See the effect of smaller buys under higher costs in the later period.');
 text('stressReason',later?'Keep gained $0.331336 at standard costs in this period. Without the biggest DOGE sale it lost $1.292472. Only 83 sales closed. Higher costs cut the count to 31.':'Keep cleared 100 sales here. Buying and holding three coins earned more at both cost levels. The later test fell below 100 sales and lost money under higher costs.');
 text('vote',(later?'2024 to November 2026':'2020 to 2023')+', '+(high?'higher':'standard')+' costs. '+titles[mode]+'. Ending cash '+money(data.final,6)+'. '+data.sales+(data.sales===1?' sale. ':' sales. ')+lead);
 paint();
}
