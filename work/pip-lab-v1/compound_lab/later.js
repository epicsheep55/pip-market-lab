function later(){
 const r=state.rate/100;
 const hurdle=4000/r;
 let n=0;
 while(40000*Math.pow(1+r,n)<hurdle)n++;
 const gain=k=>40000*Math.pow(1+r,k-1)*r;
 const item=(k,v,t)=>'<div><span>'+k+'</span><strong>'+v+'</strong><span>'+t+'</span></div>';
 const yr=Math.floor(n/12),mo=n%12;
 const duration=(yr?yearName(yr)+' ':'')+(mo?mo+(mo===1?' month':' months'):'');
 $('waitMetrics').innerHTML=item('Required starting balance',usd(hurdle,0),'For a $4,000 gain that month')+
  item('First $4,000 gain','Month '+(n+1),'Starts after '+duration.trim())+
  item('Rate per year',pct(Math.expm1(12*Math.log1p(r))),'With everything reinvested');
 $('laterNote').textContent='At '+state.rate+'% per month, the first month gains '+usd(40000*r)+'. Month '+n+' gains '+usd(gain(n))+'. Month '+(n+1)+' would be the first above the target, at '+usd(gain(n+1))+'.';
}
group('rate',[0.5,1,2,5].map(v=>[v,v+'%']),later);
later();
