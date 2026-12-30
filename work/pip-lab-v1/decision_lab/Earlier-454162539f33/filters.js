function signedCents(x,p=2){
 if(x==null)return 'Unknown';
 if(x!==0&&Math.abs(x)<50)return sign(x)+'<0.01¢';
 return sign(x)+cents(Math.abs(x),p);
}
function gainStr(x){return tone(x,signedCents(x))}
function testBook(id,label,t,r){
 const rnd=id!=='turn';
 const info=rnd?[['Random average',gainStr(t.random)],['Versus random',t.n?gainStr(t.net-t.random):'No choice']]:
                [['Price difference',gainStr(t.price)],['Charges saved',gainStr(t.saved)]];
 const kept=rnd?t.n+' of '+r.n+' sales':unit(t.n,'sale')+' · new schedule';
 const note=!t.n?'No purchases. Cash was unchanged.':!rnd?'Some picks can move to a new time.':
             t.net>0&&t.net<t.random?'Profitable, but below the random average.':
             t.net>0&&t.less<=0?'One sale accounts for the profit.':
             t.net>0?'Ahead of cash on this history.':
             t.net>r.base?'A smaller loss than the original.':'Keeping cash did better.';
 return '<article id="pick-'+id+'" class="box filterCard"><p class="label">'+kept+
   '</p><h3>'+label+'</h3><p class="filterChange">'+gainStr(t.net)+'</p>'+
   dl([...info,['Without best gain',gainStr(t.less)],['At higher cost',gainStr(t.high)]])+
   '<p class="filterNote">'+note+'</p></article>';
}
function expectation(r){
 const data=[['Standard cost',r.standard],['Higher cost',r.higher]];
 const clock=data.map(([label,v])=>{
   const short=r.n<100;
   const result=short?'<span class="warn">Too few sales</span>':gainStr(v.best);
   const pct=(100*v.max/Math.max(r.n,100)).toFixed(4);
   const mark=(10000/Math.max(r.n,100)).toFixed(4);
   return '<div class="forecast"><div class="row"><h3>'+label+'</h3><strong>'+result+'</strong></div>'+
     '<p>'+(short?unit(100-r.n,'sale')+' short of 100, even before costs.':'Best possible net on '+v.count+' sales with hindsight.')+'</p>'+
     '<div class="stripe" aria-hidden="true"><i style="width:'+pct+'%"></i><b style="left:'+mark+'%"></b></div>'+
     '<p>At most <strong>'+v.max+'</strong> sales could keep the total above $8.</p></div>';
 }).join('');
 return '<div class="box future"><div class="row"><h3>What if we knew the future?</h3><span class="onlyLimit">Hindsight only</span></div>'+
   '<p>Keep at least 100 of the original sales. Even with every outcome known, the best choice can still lose. The line marks 100 sales.</p>'+
   '<div class="futureGrid">'+clock+'</div><p>These limits assume every purchase fits the budget. They cannot predict which sales to keep.</p></div>';
}
function filterDisplay(){
 const group=s.filterGroup,period=s.filterTime,broad=group==='majors',later=period==='later';
 const row=D.filters.rows[group+'|'+s.filterRule+'|'+period];
 const name=D.filters.names[s.filterRule-1];
 const span=broad?(later?'Feb – Jul 2026':'Aug 2025 – Jan 2026'):(later?'Jun – Nov 2026':'Dec 2025 – May 2026');
 const all=Object.entries(D.filters.rows).filter(([k,r])=>k.endsWith('|'+period)&&r.base!=null).map(([k,r])=>r);
 const enough=all.filter(r=>r.n>=100);
 const pass=enough.filter(r=>r.higher.best>0);
 const stats='<aside class="whole"><strong>Across both baskets</strong><p>'+all.length+' of 24 histories were complete. '+enough.length+' had at least 100 sales. '+(pass.length||'None')+' could keep 100 and finish ahead at higher cost, even with perfect hindsight.</p></aside>';
 $('dates').textContent=span+' · UTC';
 $('priced').textContent=unit(row.n,'completed sale');
 const title=name+', '+span+'. ';
 if(row.gap||row.canceled){
   const label=row.gap?'Missing sale price':'One canceled purchase';
   const why=row.gap?'The original schedule stopped with one position unpriced. A filter could skip that purchase, but the rest of the schedule is missing.':
       'One scheduled opening had no price. Last five counts this as a missed purchase. The other comparisons exclude the history.';
   $('answers').innerHTML='<div class="box missing"><p class="meta warn">No common comparison</p><h3>'+label+'</h3><p>'+why+' This page leaves the comparison open.</p></div>';
   $('foresight').innerHTML=stats;
   $('announce').textContent=title+label+'. Comparison excluded.';
   return;
 }
 const base='<div class="baseResults">'+[['Original net',gainStr(row.base)],['Ending balance',usd(CASH+row.base,4)],['Hold SOL',gainStr(row.sol)],['Keep cash','0.00¢']].map(([k,v])=>'<div><span class="label">'+k+'</span><strong>'+v+'</strong></div>').join('')+'</div>';
 const filtered=testBook('week','Stronger weeks',row.week,row)+testBook('five','Last five',row.five,row)+(row.turn?testBook('turn','Turnover',row.turn,row):'');
 $('answers').innerHTML=base+'<div class="row compareLabel"><h3>Net change from $8</h3><p>Standard costs · Each rule tested separately</p></div><div class="filterCards'+(row.turn?' third':'')+'">'+filtered+'</div>';
 $('foresight').innerHTML=expectation(row)+stats;
 $('announce').textContent=title+'Original '+signedCents(row.base)+'. Stronger weeks '+signedCents(row.week.net)+'. Last five '+signedCents(row.five.net)+'.'+(row.turn?' Turnover '+signedCents(row.turn.net)+'.':'');
}
function initFilters(){
 Object.assign(s,{filterGroup:'majors',filterRule:'10',filterTime:'later'});
 choose('filterGroup',[['majors','Broad'],['solana','Solana']],filterDisplay);
 choose('filterTime',[['validation','Earlier'],['later','Later']],filterDisplay);
 const select=$('filterRule');
 D.filters.names.forEach((name,i)=>select.append(new Option(name,String(i+1))));
 select.value=s.filterRule;
 select.addEventListener('change',()=>{s.filterRule=select.value;filterDisplay()});
 filterDisplay();
}
