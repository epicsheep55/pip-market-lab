const pricing={standard:'0.20% plus $0.0031',lower:'0.10% plus $0.00031',higher:'0.50% plus $0.0062'};
const methods={mix:'Adaptive mix',selection:'Monthly picker'};
const pnl=v=>dollars(v,2,true);
const textMoney=v=>v<0?'lost '+dollars(-v):v>0?'earned '+dollars(v):'broke even';
function result(){
 const block=records[state.rule],n=state.period==='year'?12:16;
 const a=block['moving|'+state.fee],b=block['flat|'+state.fee];
 const moving=a[state.period],fixed=b[state.period],ev=a.monthly.slice(0,n),alt=b.monthly.slice(0,n);
 const title=methods[state.rule],gap=moving.net-fixed.net;
 $('intro').textContent='Both alternatives below start once with $40,000. One buys with 7.75% of the balance after each sale. The other buys with $3,100 every time. We kept the same buy and sell dates for each pair.';
 $('terms').textContent=title+' · Aug 2025 to '+date(ev[n-1].month)+' · '+pricing[state.fee]+' on each side. No withdrawals.';
 const field=(label,value,detail,cls='light')=>'<div><span>'+label+'</span><strong class="'+cls+'">'+value+'</strong><span>'+detail+'</span></div>';
 $('totals').innerHTML=field('Reinvested balance',dollars(moving.end),pnl(moving.net)+' after costs',clean(moving.net))+
 field('Per month on average',pnl(moving.net/n),moving.negative+' losing months',clean(moving.net))+
 field('Effect of resizing',pnl(gap),'Compared with fixed purchases',clean(gap));
 const endpoints=set=>[40000,...set.map(v=>v.end/1e6)];
 const brief='After '+n+' months the moving balance was '+dollars(moving.end)+' and the fixed one was '+dollars(fixed.end)+'.';
 plot('evidencePlot',endpoints(ev),endpoints(alt),null,brief+' Full values in the monthly table.',i=>i===0?'Start':date(ev[i-1].month).replace(' 20',' ’'));
 const goal=n*4000e6;
 const shortfall=goal-moving.net;
 const message='With reinvestment, '+title+' '+textMoney(moving.net)+' in '+n+' months. '+(shortfall>0?'That was '+dollars(shortfall)+' short of the '+dollars(goal,0)+' gain required.':'That cleared the '+dollars(goal,0)+' target.')+' '+moving.four+' of '+n+' months earned at least $4,000.';
 $('takeaway').textContent=message;
 const high=ev.findIndex(m=>m.end>=44000e6);
 const best=ev.reduce((x,y)=>x.net>=y.net?x:y);
 const top=ev.reduce((x,y)=>x.end>=y.end?x:y);
 const line='The best single month earned '+dollars(best.net)+' in '+date(best.month)+'.';
 if(high>=0){
  const m=ev[high];
  let low=high;
  while(low+1<ev.length&&ev[low+1].net<0)low++;
  const share=a.following;
  $('thresholdTitle').textContent='The account passed $44,000 in '+date(m.month);
  $('thresholdBody').textContent='It closed the month at '+dollars(m.end)+'. The next purchase grew to '+dollars(share)+' from $3,100.'+
   (low>high?' After '+(low-high)+' losing months it stood at '+dollars(ev[low].end)+' in '+date(ev[low].month)+'.':'')+' '+line;
 }else{
  $('thresholdTitle').textContent='The highest monthly close was '+dollars(top.end);
  $('thresholdBody').textContent='The account peaked at a month end in '+date(top.month)+'. No month closed at $44,000 or higher. '+line;
 }
 const row=(name,read)=>'<tr><th scope="row">'+name+'</th><td>'+read(moving)+'</td><td>'+read(fixed)+'</td></tr>';
 $('resultsGrid').innerHTML='<table aria-label="Paired simulation results"><thead><tr><th scope="col">After costs</th><th scope="col">Reinvest</th><th scope="col">Fixed</th></tr></thead><tbody>'+
 row('Final balance',v=>dollars(v.end))+
 row('Net change',v=>pnl(v.net))+
 row('Largest decline',v=>dollars(-v.draw))+
 row('Net without best sale',v=>pnl(v.no_best_net))+
 row('Trading costs',v=>dollars(v.fixed+v.proportional))+
 row('Priced sales',v=>v.n)+
 row('Months at $4k or more',v=>v.four+' / '+n)+
 row('Losing months',v=>v.negative+' / '+n)+
 '</tbody></table>';
 $('risk').textContent='Purchases with resizing ranged from '+dollars(moving.minimum)+' to '+dollars(moving.maximum)+'. Over the same dates cash kept $40,000. One $3,100 SOL hold '+textMoney(moving.sol)+' after the same cost assumptions. Both chart lines can overlap when results are close.';
 const cell=v=>'<td class="'+clean(v.net)+'">'+pnl(v.net)+'<small>'+dollars(v.end)+'</small></td>';
 $('book').innerHTML='<table aria-label="Monthly gain above the closing balance"><thead><tr><th scope="col">Month</th><th scope="col">Reinvest</th><th scope="col">Fixed</th></tr></thead><tbody>'+
 ev.map((v,i)=>'<tr><th scope="row">'+date(v.month)+'</th>'+cell(v)+cell(alt[i])+'</tr>').join('')+'</tbody></table>';
 $('resultsLive').textContent=message+' '+brief;
}
group('rule',Object.entries(methods),result);
group('period',[['year','12 months'],['full','16 months']],result);
group('fee',[['lower','Lower'],['standard','Standard'],['higher','Higher']],result);
result();
let frame;
window.addEventListener('resize',()=>{
 cancelAnimationFrame(frame);
 frame=requestAnimationFrame(()=>{goal();result()});
});
