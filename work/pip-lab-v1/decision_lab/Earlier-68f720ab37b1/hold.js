const labels={
 Absolute:['Stay positive','Keep a coin while its four-week return stays positive, even if it drops out of the top five.'],
 Relative:['Beat majors','Require each coin to gain and beat the equal average return of BTC, ETH and BNB to enter or stay.'],
 Keep:['Stay in top 5','Keep an existing pick while its four-week return stays positive and it ranks among the top five.'],
 Once:['Stop once','Sell each coin after a 15% decline and keep the proceeds in cash.'],
 Wait:['Reenter later','After a stop, wait until the next full calendar month is over. Then try that coin again.'],
 Hold:['Hold majors','Hold the same BTC, ETH and BNB purchases through the last close, including through declines.']
};
const rates={standard:'0.20% plus $0.0031 per side',stress:'0.50% plus $0.0062 per side',low:'0.10% plus $0.00031 per side'};
function withBest(){return s.remove==='full'}
function amount(a){return withBest()?a.final:CASH+a.without_best}
function accounts(){return D.long[s.years+'-'+s.longCost]}
function detailLong(){
 const a=accounts()[s.strategy],final=amount(a);
 $('longDetail').innerHTML='<p class="meta">'+labels[s.strategy][0]+'</p><p class="big">'+usd(final,4)+'</p>'+
 '<p class="note">'+tone(final-CASH,plus(final-CASH,4))+' versus $8'+(withBest()?'':' without best sale')+'</p>'+
 dl([['Full result',usd(a.final,4)],['Before costs',plus(a.gross,4)],['Charges',usd(a.fees,4)],['Without best sale',usd(CASH+a.without_best,4)],['Sales · full path',a.sales+' / 100 minimum'],['Worst decline',a.drawdown.toFixed(2)+'%'],['Budget refusals',a.rejected]])+
 '<p class="muted">'+labels[s.strategy][1]+'</p>';
 $('announce').textContent=labels[s.strategy][0]+', '+usd(final,4)+' ending balance. '+a.sales+' sales in the full account.';
}
function renderLong(){
 const all=accounts(),keys=Object.keys(labels);
 const end=keys.map(k=>amount(all[k]));
 const lo=Math.min(...end,CASH),hi=Math.max(...end,CASH),pad=Math.max(30000,(hi-lo)*.06);
 const at=y=>100*(y-lo+pad)/(hi-lo+pad*2);
 const center=at(CASH);
 for(const [i,key] of keys.entries()){
  const data=all[key],bal=end[i],n=at(bal);
  const row=$('bars').children[i];
  row.setAttribute('aria-pressed',String(s.strategy===key));
  row.setAttribute('aria-label',labels[key][0]+', '+usd(bal,4)+', '+plus(bal-CASH,4)+' versus cash');
  row.innerHTML='<span>'+labels[key][0]+'</span><span class="scale" aria-hidden="true"><i class="bar '+(bal>=CASH?'good':'bad')+'" style="left:'+Math.min(n,center)+'%;width:'+Math.abs(n-center)+'%"></i><i class="centre" style="left:'+center+'%"></i><i class="endmark '+(bal>=CASH?'good':'bad')+'" style="left:'+n+'%"></i></span><span class="right '+ink(bal-CASH)+'">'+usd(bal)+'</span>';
 }
 $('basis').textContent='White line = $8. '+rates[s.longCost]+'. '+(withBest()?'All sales included.':'Largest gain removed if present. No replacement.');
 const a=all.Absolute,r=all.Relative,hold=all.Hold;
 $('longInsight').textContent='Against holding BTC, ETH and BNB, Stay positive finished '+plus(amount(a)-amount(hold),3)+' and Beat majors finished '+plus(amount(r)-amount(hold),3)+'. '+(withBest()?'Select a row to inspect its full account.':'Charges, sales and drawdown still describe the full account.');
 detailLong();
}
function initLong(){
 choose('years',[['early','2020–23'],['later','2024–Nov 2026']],renderLong);
 choose('longCost',[['standard','Standard'],['stress','Higher']],renderLong);
 choose('remove',[['full','All sales'],['less','Without best']],renderLong);
 for(const key of Object.keys(labels)){
  const b=document.createElement('button');b.className='pick';b.dataset.v=key;
  b.addEventListener('click',()=>{s.strategy=key;renderLong()});
  $('bars').appendChild(b);
 }
 renderLong();
}
