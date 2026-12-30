const $=s=>document.getElementById(s);
const presets={M:'4000',B:'40000',j:'1',Y:'20',f:'20',r:'10',w:'4',g:'7',C:'1000'};
const fields={
 M:['Monthly income goal','$',1,1000000,'$1 to $1,000,000'],
 B:['Starting balance','$',1,1000000000,'$1 to $1 billion'],
 j:['Monthly gain at payout','%',1,1000,'0.01% to 10%'],
 f:['Growth share in one month','%',100,10000,'1% to 100%'],
 Y:['Years to build','yr',1,80,'1 to 80 years'],
 r:['Annual gain example','%',1,10000,'0.01% to 100%'],
 w:['First withdrawal per year','%',1,10000,'0.01% to 100%'],
 g:['Annual growth after fees','%',-5000,5000,'−50% to 50%'],
 C:['Added at each month end','$',0,1000000,'$0 to $1,000,000']};
const maps={pace:['M','Y','j','f'],scale:['B','j','M','r'],growth:['M','C','Y','g','w'],years:['M','r']};
const prompts={
 pace:'Start with $8, reinvest every gain and make no deposits. The monthly gain at payout applies only after the building years.',
 scale:'Keep the starting balance unchanged when withdrawing each month. The annual example is a separate way to size the income goal.',
 growth:'Start with $8. Add savings after each month’s return. The withdrawal example begins after the saving years.',
 years:'The annual gain example sets the initial balance. Only the order of the two fictional years changes.'};
const quick={pace:[['M','4000','$4k goal'],['M','10000','$10k goal'],['Y','10','10 years'],['Y','20','20 years']],scale:[['B','8','$8'],['B','12000','$12k'],['B','40000','$40k'],['B','400000','$400k']],growth:[['C','0','No additions'],['C','1000','$1k monthly'],['Y','30','30 years']],years:[['r','4','4%'],['r','10','10%'],['r','60','60% stress']]};
let view='pace',values={...presets};
const pc=n=>n.toLocaleString('en-US',{maximumFractionDigits:2})+'%';
const profit=n=>n<0?'<span class="negative">−'+fmt(-n)+'</span>':'<span class="positive">+'+fmt(n)+'</span>';
const stat=(label,value,note,id='')=>'<div class="stat"><span>'+label+'</span><strong'+(id?' id="'+id+'"':'')+'>'+value+'</strong><span>'+note+'</span></div>';
const head=(a,b)=>'<div class="boxTitle"><h2>'+a+'</h2><span class="pill">'+b+'</span></div>';
const list=rows=>'<dl>'+rows.map(([k,v])=>'<div><dt>'+k+'</dt><dd>'+v+'</dd></div>').join('')+'</dl>';
const box=content=>'<section class="box">'+content+'</section>';
const call=text=>'<p class="note">'+text+'</p>';
const group=(rows,extra='')=>'<div class="stats '+extra+'">'+rows.join('')+'</div>';
function paceMath(M,j,Y,f){
 const capital=up(10000n*BigInt(M),BigInt(j));
 const monthlyRate=Math.expm1(Math.log(Number(capital)/8)/(12*Y)),annualRate=Math.expm1(Math.log(Number(capital)/8)/Y);
 const coreRate=Math.expm1(Math.log1p(.05)/12);
 const fraction=f/10000;
 const growthRate=(monthlyRate-(1-fraction)*coreRate)/fraction;
 const growth=1000*fraction,core=1000-growth;
 return {capital,monthlyRate,annualRate,coreRate,growthRate,growth,core};
}
function money(v){return (v<0?'−':'')+Math.abs(v).toLocaleString('en-US',{style:'currency',currency:'USD',minimumFractionDigits:2,maximumFractionDigits:2})}
function paceView({M,j,Y,f}){
 const x=paceMath(M,j,Y,f);
 const cap=dollars(x.capital);
 const draw=target(M,400);
 const other=[4000,10000].map(goal=>{
    const t=paceMath(goal,j,Y,f);
    return [dollars(goal)+'/mo',dollars(t.capital)+' · '+pc(t.monthlyRate*100)+'/mo'];
 });
 const rate=x.monthlyRate*100;
 const aim=x.capital<1000n?'Your goal here is under $1,000, so the example below is a separate illustration. ':'';
 return box(head('What the whole account needs','Reinvested')+
   group([stat('Balance for '+dollars(M)+'/mo',cap,'At '+pc(j/100)+' monthly after costs','cap'),
     stat('Growth from $8',pc(rate)+'/mo',pc(x.annualRate*100)+' effective per year for '+Y+' years','rate')])+
   '<p class="label">Goal · Balance needed · Monthly pace from $8</p>'+list(other)+
   call('These are required returns, not a forecast. Changing strategies or moving gains to Core still leaves the whole account needing this pace. Losing months count.'))+
 box(head('One month at $1,000','Illustrative split')+
   '<div class="splitbar" aria-hidden="true"><i style="width:'+String(f/100)+'%"></i></div>'+
   '<div class="legend"><span class="core">Core '+money(x.core)+'</span><span class="active">Growth '+money(x.growth)+'</span></div>'+
   list([['Core gain at 5% a year',money(x.core*x.coreRate)],['Growth change needed',money(x.growth*x.growthRate)+' · '+pc(x.growthRate*100)],['Whole account change needed',money(1000*x.monthlyRate)]])+
   call(aim+'This month follows the same pace. A smaller Growth share gives that portion more work. A 10% fall in Growth instead would leave '+money(x.core*(1+x.coreRate)+x.growth*.9)+' in total. Figures round independently.'))+
 box(head('A separate spending example','Annual draw')+
   '<p class="text">At an initial 4% annual withdrawal, '+dollars(M)+' per month corresponds to <strong>'+dollars(draw)+'</strong>. This assumes a different way of drawing income. It does not promise that principal will last.</p>');
}
function scaleView({M,B,j,r}){
 const gain=BigInt(B)*BigInt(j)*Q/10000n;
 const reinvested=qdiv(BigInt(B)*Q*(10000n+BigInt(j))**12n,10000n**12n);
 const cap=target(M,r);
 const factor=(k)=>qdiv(BigInt(B)*Q*BigInt(100+k)**12n,100n**12n);
 return box(head('If each month earned '+pc(j/100),'Hypothetical')+
    group([stat('Income per month',fmt(gain),'On '+dollars(B)+' before tax','gain'),stat('Withdrawn in a year',fmt(12n*gain),'With principal held steady','paid')])+
    list([['After 12 months if reinvested',fmt(reinvested)],['Monthly gain needed for '+dollars(M),pctValue(M,B)],['Simple annual gain needed',pctValue(M,B,12)],['Monthly gain needed on $8 alone',pctValue(M,8)],['Cost of a 10% loss',money(B*.1)]])+
    call('Constant returns are a strong assumption. Withdrawing the gain each month leaves less capital to compound.'))+
 box(head('What an annual rate implies','Simple arithmetic')+
    '<p class="text">To generate '+dollars(12*M)+' a year at '+pc(r/100)+' while keeping the same dollar balance takes <strong id="incomeCap">'+dollars(cap)+'</strong>.</p>'+
    list([3,4,5,10,20].map(k=>[k+'% annual gain',dollars(target(M,k*100))]))+
    call('Reinvesting 10% every month would turn '+dollars(B)+' into '+fmt(factor(10))+' in a year. At 25% monthly it would be '+fmt(factor(25))+'. Neither is a reasonable income assumption for Pip.'));
}
function chart(x){
 const items=x.series,top=Math.max(...items.map(k=>Number(k.value)),Number(x.principal));
 const points=key=>items.map((p,i)=>(7+i/(items.length-1)*606).toFixed(2)+','+(157-Number(p[key])/top*146).toFixed(2)).join(' ');
 return '<figure><div class="legend"><span class="active">Balance</span><span class="core">Money added incl. $8</span></div>'+
 '<svg aria-hidden="true" viewBox="0 0 620 164" width="620" height="164" class="graph"><defs><linearGradient id="shade" x2="0" y2="1"><stop stop-color="#50f1bb" stop-opacity=".18"/><stop offset="1" stop-color="#50f1bb" stop-opacity="0"/></linearGradient></defs>'+
 '<path d="M7 11H613M7 60H613M7 109H613M7 157H613" stroke="#30454b" stroke-dasharray="3 6" fill="none"/>'+
 '<polygon fill="url(#shade)" points="7,157 '+points('value')+' 613,157"/><polyline points="'+points('value')+'" fill="none" stroke="#74f2bf" stroke-linecap="round" stroke-width="3"/><polyline points="'+points('principal')+'" fill="none" stroke="#a7c3ff" stroke-width="2.5" stroke-dasharray="6 5"/></svg>'+
 '<figcaption><span>Start · $8</span><span>Year '+(items.length-1)+'</span></figcaption></figure>';
}
function growthView({M,C,Y,g,w}){
 const x=savings(M,w,Y,g,C),met=x.together>=x.need*Q;
 return box(head('After '+Y+' years','Savings included')+
    group([stat('$8 alone',compact(x.alone),'All growth reinvested','alone'),stat('With monthly additions',compact(x.together),dollars(C)+' at each month end','combined')])+
    chart(x)+list([['Total principal contributed',fmt(x.principal)],['First year’s illustrative monthly draw',compact(x.monthlyDraw)]])+
    call('Both lines start at $8. The dashed line shows money contributed before any gains or losses.'))+
 box(head('What would fund the goal?',met?'Goal met in example':'Below goal')+
    list([[pc(w/100)+' first-year withdrawal',dollars(x.need)+' target'],['Monthly savings needed',dollars(x.required)],['Growth assumption',pc(g/100)+' a year']])+
    call('Figures use unrounded balances. '+(x.required>1000000n?'The required addition exceeds this tool’s input range. ':'')+'The withdrawal rate and growth rate are different. Neither rate is guaranteed.'));
}
function yearsView({M,r}){
 const cap=target(M,r);
 const runs=[path(M,cap,true),path(M,cap,false)];
 return box(head('Same returns, different order','Two years')+
  '<p class="text">Start at <strong id="startYears">'+dollars(cap)+'</strong>, the amount in the '+pc(r/100)+' annual example. Withdraw '+dollars(M)+' at the end of each month until the money runs out.</p>'+
  group(runs.map((v,i)=>stat(i?'−8% then +32%':'+32% then −8%',fmt(v.end),'Left after two years','end'+i)))+
  '<p class="label">Without withdrawals, both finish at '+fmt(qdiv(cap*Q*12144n,10000n))+'.</p>'+
  call('Losses early in retirement can force you to sell more while prices are down. Both examples have the same 21.44% two-year growth before withdrawals.'))+
  runs.map((x,i)=>box(head(i?'Loss first':'Gain first',x.missed?'Payment shortfall':'All payments met')+
    list([['After one year',fmt(x.points[12])],['Total paid',fmt(x.paid)],['Unpaid amount',fmt(x.shortfall)],['First incomplete month',x.missed||'None']]))).join('');
}
