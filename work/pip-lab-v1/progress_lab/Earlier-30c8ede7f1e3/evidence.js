const amount=(v,plus=false)=>(v<0?'−':v>0&&plus?'+':'')+'$'+(Math.abs(v)/1e6).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
const tariffs={standard:'0.20% plus $0.0031',lower:'0.10% plus $0.00031',higher:'0.50% plus $0.0062'};
function scaledView(){
 const blocks=records.scaled[state.cost], rows=blocks.flat();
 const month=m=>new Date(m+'-01T00:00:00Z').toLocaleDateString('en-GB',{month:'short',year:'numeric',timeZone:'UTC'});
 const sign=v=>v<0?'rose':v>0?'teal':'light';
 const total=set=>set.reduce((s,r)=>s+r.net,0);
 const goal=4000e6;
 const a=total(rows), max=Math.max(...rows.map(v=>v.net)), missed=a-max;
 const md=rows.map(v=>v.net).sort((a,b)=>a-b);
 const median=(md[7]+md[8])/2;
 const field=(title,metric,desc,style='light')=>'<div><span>'+title+'</span><strong class="'+style+'">'+metric+'</strong><span>'+desc+'</span></div>';
 const met=rows.filter(v=>v.net>=goal).length;
 $('tariff').textContent=tariffs[state.cost]+' each way. The $4,000 goal takes 10% of the starting balance.';
 $('scaled').innerHTML=field('Average month',amount(a/16,true),rows.filter(v=>v.net<0).length+' losing months',sign(a))+
 field('Middle result',amount(median,true),'Median of 16 months',sign(median))+
 field('Met $4,000',met+' / 16',rows.filter(v=>v.net>=400e6).length+' months earned at least $400');
 $('calendars').innerHTML=blocks.map((block,index)=>{
  const t=total(block);
  return '<section><h4>Test '+(index+1)+' · '+block.length+' months</h4><ul>'+block.map(row=>
    '<li><span>'+month(row.month)+'</span><b class="'+sign(row.net)+'">'+amount(row.net,true)+'</b></li>'
  ).join('')+'</ul><div class="space"><span>Net</span><b class="'+sign(t)+'">'+amount(t,true)+'</b></div></section>'
 }).join('');
 $('best').textContent='The best month earned '+amount(max)+'. Add up the other 15 months and the result was '+(missed<0?'a loss of ':'a gain of ')+amount(Math.abs(missed))+'. This comparison removes one month after seeing its results.';
 $('scaleLive').textContent=tariffs[state.cost]+' each way. Average month '+amount(a/16,true)+'. '+met+' months reached the goal.';
}
buttons('cost',[['lower','Lower'],['standard','Standard'],['higher','Higher']],scaledView);
scaledView();
