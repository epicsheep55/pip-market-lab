// Run in a disposable offline copy. The published page has no testing hooks.
window.checkRenderings=function(){
 const data=JSON.parse(document.querySelector('#data').textContent);
 const issues=[];
 const get=id=>document.getElementById(id);
 const choose=(k,v)=>document.querySelector('input[name="'+k+'"][value="'+v+'"]').click();
 const actual=()=>[...get('tests').rows].map(row=>[...row.cells].map(cell=>cell.textContent.trim()));
 const ensure=(ok,point,key)=>{if(!ok)issues.push({key,point});};
 let states=0;
 try{
  for(const [key,study] of Object.entries(data)){
   const [feed,micro,hours]=key.split('-');
   choose('source',feed);
   choose('fee',micro);
   choose('hold',hours);
   const L=study.full, R=study.restart;
   const titles=get('reason').textContent.toLowerCase();
   ensure(titles.includes(feed)&&titles.includes(+micro?'extra':'base')&&titles.includes((+hours/24)+' day'),'status',key);
   ensure(get('amount').textContent==='$'+L.cash,'cash',key);
   ensure(get('change').textContent.includes(L.net)&&get('change').textContent.includes(L.pct+'%'),'net',key);
   ensure(get('overlap').textContent.includes(String(R.sales)),'overlap',key);
   for(const h of [24,48,72]){
    const long=data[feed+'-'+micro+'-'+h].full;
    ensure(get('end'+h).textContent==='$'+long.cash&&get('sales'+h).textContent===long.sales+' sales','hold '+h,key);
   }
   const rows=actual();
   for(const [rowIndex,field] of ['cash','no_best','no_asset','no_month','sales'].entries()){
    ensure(rows[rowIndex][1].includes(L[field])&&rows[rowIndex][2].includes(R[field]),field,key);
   }
   ensure(rows[1][1].includes(L.best)&&rows[1][2].includes(R.best)&&rows[2][1].includes(L.top)&&rows[2][2].includes(R.top),'best identifiers',key);
   const lines=[...get('graph').querySelectorAll('g path')];
   ensure(lines.length===3&&lines[2].getAttribute('d').split('V').length===L.sales+1,'chart count',key);
   ensure(get('chart').getAttribute('aria-valuemax')===String(L.sales),'chart bounds',key);
   for(const open of [false,true]){
    document.querySelectorAll('details').forEach(e=>{e.open=open;});
    const report=window.checkViewport();
    if(report.length)issues.push({key,open,report:report.slice(0,4)});
    states++;
   }
  }
 }finally{
  choose('source','kucoin');choose('fee',0);choose('hold',48);
  document.querySelectorAll('details').forEach(e=>{e.open=false;});
  document.activeElement?.blur();
  window.scrollTo(0,0);
 }
 return {states,issues:issues.slice(0,8)};
};
window.checkSaleLabels=function(){
 const data=JSON.parse(document.getElementById('data').textContent);
 const chart=document.getElementById('chart');
 const choose=(k,v)=>document.querySelector('input[name="'+k+'"][value="'+v+'"]').click();
 const press=key=>chart.dispatchEvent(new KeyboardEvent('keydown',{key,cancelable:true}));
 let sales=0,tiny=0;
 for(const [key,study] of Object.entries(data)){
  const [feed,micro,hours]=key.split('-');
  choose('source',feed);choose('fee',micro);choose('hold',hours);
  press('Home');
  for(const [index,p] of study.full.path.entries()){
   press('ArrowRight');
   const label=chart.getAttribute('aria-valuetext');
   const amount=(Number(p[3])<0?'−':Number(p[3])>0?'+':'')+'$'+p[3].replace(/^-/,'');
   if(!label.includes(amount)||!label.includes('$'+p[1])||!label.includes(p[2])||
      label.includes(' stop')!==Boolean(p[4])||Number(chart.getAttribute('aria-valuenow'))!==index+1)
      throw Error('Unexpected sale '+key+' '+index);
   sales++;
   if(p[3].split('.')[1].length>4)tiny++;
  }
 }
 choose('source','kucoin');choose('fee',0);choose('hold',48);
 return {sales,tiny};
};
