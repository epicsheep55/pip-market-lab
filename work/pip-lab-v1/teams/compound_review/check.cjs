// Independent PIP-207 screen checker. Receipts remain separate per page.
'use strict';
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {pathToFileURL,fileURLToPath}=require('node:url'),{isDeepStrictEqual:same}=require('node:util');
const {withBrowser}=require('../../../pip-next-lab/lab.cjs');
const dir=__dirname,lab=path.resolve(dir,'../..'),root=path.resolve(lab,'../..');
const get=f=>fs.readFileSync(f),hash=b=>crypto.createHash('sha256').update(b).digest('hex');
const valid=process.argv[2]?.match(/^(?:View-)?([a-f0-9]{12})(?:\.html)?$/),release=process.argv.includes('--released');
if(!valid)throw Error('Use the twelve hex digits of the preview or release digest.');
const id=valid[1],full=process.argv.includes('--full'),name=release?process.argv[process.argv.indexOf('--released')+1]:null;
if(release&&!/^[A-Za-z0-9_-]+\.html$/.test(name))throw Error('Use a simple local HTML page name');
const file=release?path.join(root,'outputs/Pip-Strategies',name):path.join(lab,'compound_lab','View-'+id+'.html');
const url=pathToFileURL(file).href;
const code=get(file),digest=hash(code),html=code.toString('utf8').replace(/\r\n?/g,'\n');
if(!digest.startsWith(id))throw Error('Incorrect digest');
const stem=(release?'Released-':'View-')+id+(full?'-full':'-quick');
const output={sha256:digest,checker:hash(get(__filename)),full,release,source:{},links:[],errors:[],warnings:[],
  browserErrors:0,blockedRequests:0,permittedRequests:0,layouts:[],keyboard:[],navigation:[],shots:[],forced:[]};
const verify=(ok,why)=>{if(!ok)output.errors.push(why)};
function data(f){
  const b=get(path.join(dir,f));output.source[f]=hash(b);return JSON.parse(b);
}
const H=data('Reference.json'),W=data('Wait.json'),M=data('Months.json'),L=data('Ledgers.json');
for(const [f,sig] of Object.entries(L.inputs))verify(hash(get(path.join(dir,'..',f)))===sig,'source altered '+f);
for(const [f,sig] of Object.entries(M.sources))verify(hash(get(path.join(dir,f)))===sig,'expectation altered '+f);
const js=html.match(/<script>([\s\S]*?)<\/script>/)[1];
const csp=crypto.createHash('sha256').update(js).digest('base64');
verify(html.includes("script-src 'sha256-"+csp+"'")&&html.includes("connect-src 'none'")&&html.includes("default-src 'none'"),'CSP');
const stored=JSON.parse(js.match(/^const records=(\{.*\});/m)[1]);
verify(same(stored,L.records),'all 192 months and 24 summaries');
const whole=n=>'$'+String(n).replace(/\B(?=(\d{3})+(?!\d))/g,',');
const usd=s=>whole(String(s).split('.')[0])+'.'+String(s).split('.')[1];
const money=(v,plus=false)=>{
  const hundredths=Math.floor((Math.abs(v)+5000)/10000);
  return (v<0?'−':v>0&&plus?'+':'')+whole(Math.floor(hundredths/100))+'.'+String(hundredths%100).padStart(2,'0');
};
const pl=v=>money(v,true);
const months=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sept','Oct','Nov','Dec'];
const month=m=>months[Number(m.slice(5))-1]+' '+m.slice(0,4);
const histories={};
for(const rule of ['mix','selection'])for(const len of [12,16])for(const fee of ['lower','standard','higher']){
  const period=len===12?'year':'full',a=L.records[rule]['moving|'+fee],b=L.records[rule]['flat|'+fee];
  const x=a[period],y=b[period],list=[x,y];
  const price={lower:'0.10% plus $0.00031',standard:'0.20% plus $0.0031',higher:'0.50% plus $0.0062'}[fee];
  histories[[rule,period,fee].join('|')]={
    rule,period,fee,len,price,title:rule==='mix'?'Adaptive mix':'Monthly picker',last:month(a.monthly[len-1].month),
    totals:[money(x.end),pl(x.net/len),pl(x.net-y.net)],net:pl(x.net),losses:x.negative,
    stats:list.map(v=>[money(v.end),pl(v.net),money(-v.draw),pl(v.no_best_net),money(v.fixed+v.proportional),
      String(v.n),v.four+' / '+len,v.negative+' / '+len]),
    monthly:a.monthly.slice(0,len).map((z,n)=>[month(z.month),pl(z.net),money(z.end),pl(b.monthly[n].net),money(b.monthly[n].end)]),
    paths:[a,b].map(v=>[40000,...v.monthly.slice(0,len).map(m=>m.end/1e6)]),
    text:[x.four+' of '+len,whole(4000*len),money(4000e6*len-x.net),money(Math.abs(x.net)),(x.net>0?'earned':'lost')],
    risk:[money(x.minimum),money(x.maximum),money(Math.abs(x.sol)),'$40,000','$3,100'],
    alt:[money(x.end),money(y.end)]
  };
}
const goals=H.horizons.map(r=>{
  const v=M.paths[r.months];
  return {n:r.months,years:String(r.months/12),balance:whole(r.ending_usd),delta:whole(r.net_gain_usd),
    rows:[r.monthly.nearest_percent+'%',r.effective_12_month.nearest_percent+'%','Month '+r.constant_rate_gains_usd.first_month_at_least_4000],
    summary:[usd(r.constant_rate_gains_usd.first),usd(r.constant_rate_gains_usd.last),'$0'],
    points:v.gains.map((x,i)=>['Month '+(i+1),'+'+usd(x),usd(v.closes[i+1])]),equity:v.coordinates};
});
const waits=W.rate_examples.map(row=>{
  const info=M.timelines[row.monthly_percentage];
  return {choice:row.monthly_percentage,metrics:[whole(row.required_opening_usd),'Month '+row.first_qualifying_month,info.annual_pct+'%'],
    elapsed:info.elapsed,prior:row.full_months_before_first_qualifying_month,
    amounts:[usd(row.first_month_gain_usd),usd(row.prior_gain_usd),usd(row.qualifying_gain_usd)]};
});
function matrix({goals,waits,histories,allPoints}){
  const q=s=>document.querySelector(s),many=s=>Array.from(document.querySelectorAll(s)),txt=s=>q(s)?.textContent.trim();
  const width=innerWidth,faults=[],tests={paths:0,months:0,history:0,table:0,wait:0,action:0},warnings=[];
  const need=(ok,tag,actual)=>{if(!ok)faults.push({tag,actual})};
  const eq=(a,b,tag)=>need(JSON.stringify(a)===JSON.stringify(b),tag,{a,b});
  const toggle=(name,value)=>{
    const node=q('#'+name+' [data-choice="'+value+'"]');node.click();
    need(many('#'+name+' [aria-pressed=true]').length===1&&node.getAttribute('aria-pressed')==='true','pressed '+name);
  };
  const clip=(tag,selectors)=>{
    const bad=[];
    for(const e of many(selectors)){
      if(!e.clientWidth||!e.getClientRects().length)continue;
      const r=e.getBoundingClientRect();
      if(e.scrollWidth>e.clientWidth+1||r.left < -1||r.right>innerWidth+1)bad.push([e.id||e.tagName,e.clientWidth,e.scrollWidth]);
    }
    if(document.documentElement.scrollWidth>innerWidth)bad.push('viewport');
    need(!bad.length,'clipping '+tag,bad);
  };
  function plot(id,series,tag){
    const root=q('#'+id),svg=root.querySelector('svg');
    const labs=Array.from(svg.querySelectorAll('text'));
    const left=labs.filter(el=>el.textContent.startsWith('$'));
    const convert=el=>Number(el.textContent.replace(/[$k]/g,''))*1000;
    const lo=convert(left[0]),hi=convert(left.at(-1));
    const lines=[...svg.querySelectorAll('line.base,line.guide')];
    const top=Number(lines.at(-1).getAttribute('y1')),bottom=Number(lines[0].getAttribute('y1'));
    const xa=Number(lines[0].getAttribute('x1')),xb=Number(lines[0].getAttribute('x2'));
    need(left.length===lines.length&&hi>lo&&hi>=Math.max(...series.flat())-0.0001&&lo<=Math.min(...series.flat())+.0001,'chart range '+tag);
    const boxes=labs.map(el=>el.getBBox()),vb=svg.viewBox.baseVal;
    for(const [i,b]of boxes.entries()){
      need(b.x>=-0.1&&b.y>=-0.1&&b.x+b.width<=vb.width+.1&&b.y+b.height<=vb.height+.1,'tick outside '+tag,labs[i].textContent);
      for(const a of boxes.slice(0,i))need(Math.min(a.x+a.width,b.x+b.width)-Math.max(a.x,b.x)<.2||
        Math.min(a.y+a.height,b.y+b.height)-Math.max(a.y,b.y)<.2,'tick collision '+tag,labs[i].textContent);
    }
    for(const [j,values] of series.entries()){
      const points=svg.querySelector(j?'polyline.fixed':'polyline.vary').points;
      need(points.numberOfItems===values.length,'points '+tag);
      for(let i=0;i<values.length;i++){
        const xy=points.getItem(i),price=lo+(bottom-xy.y)/(bottom-top)*(hi-lo);
        need(Math.abs(xy.x-xa-(xb-xa)*i/(values.length-1))<.001&&Math.abs(price-values[i])<.06,'coordinate '+tag,[i,j,price,values[i]]);
      }
      tests.paths++;
    }
    need(root.getAttribute('role')==='img'&&!!root.getAttribute('aria-label'),'chart label '+tag);
    return svg;
  }
  clip('static','header,.bar,nav,.panel,.seg,button,.space,.triplet>div,.notes p,summary,h2,.choice,.hero,details p,pre');
  for(const g of goals){
    toggle('years',g.years);
    const slider=q('#point'),tag='horizon '+g.n;
    eq([slider.min,slider.max,slider.value],['1',String(g.n),'1'],tag);
    eq(txt('#goalBalance'),g.balance,'target '+tag);
    need(txt('#goalDelta').includes(g.delta)&&txt('#goalDelta').includes(g.n+' months'),'net '+tag);
    eq(many('#facts dd').map(e=>e.textContent),g.rows,'rates '+tag);
    need(g.summary.every(t=>txt('#goalNote').includes(t))&&txt('#goalLive').includes(g.balance),'summary '+tag);
    plot('targetPlot',[g.equity],tag);
    const keep=allPoints?g.points.map((_,i)=>i):[0,g.n/2-1,g.n-1];
    for(const i of keep){
      const label=g.points[i];slider.value=i+1;slider.dispatchEvent(new Event('input',{bubbles:true}));
      const joined=txt('#chosenMonth')+' '+txt('#pointAmount');
      need(label.every(x=>joined.includes(x)&&slider.getAttribute('aria-valuetext').includes(x)&&q('#targetPlot').getAttribute('aria-label').includes(x)),'month '+tag,[i,joined,label]);
      const p=q('#targetPlot polyline.vary').points.getItem(i+1),c=q('#targetPlot circle');
      need(Math.abs(p.x-Number(c.getAttribute('cx')))<.001&&Math.abs(p.y-Number(c.getAttribute('cy')))<.001,'cursor '+tag,i);
      tests.months++;
    }
    clip(tag,'#facts dd,#facts div,#goalBalance,#goalDelta,#goalNote,#chosenMonth,#pointAmount,.rangeRow,#years button,.goalRight,.goalLeft');
  }
  for(const [k,amt,rate,note] of [['keep','$44,000','9.09%','$48,000'],['spend','$40,000','10.00%','10%'],['lose','$36,000','11.11%','$12,000']]){
    toggle('action',k);const card=txt('#action [aria-pressed=true]');
    need(card.includes(amt)&&card.includes(rate)&&txt('#actionNote').includes(note),'second month '+k,card);
    if(k==='lose')need(txt('#actionNote').includes('33.33%'),'two-month catch-up');
    clip('action '+k,'#action button,#action small,#action strong,#actionNote');
    tests.action++;
  }
  for(const w of waits){
    toggle('rate',w.choice);
    eq(many('#waitMetrics strong').map(e=>e.textContent),w.metrics,'wait '+w.choice);
    const caption=txt('#waitMetrics');
    need(caption.includes(w.elapsed)||caption.includes(String(w.prior)+' full months'),'elapsed '+w.choice,caption);
    const explain=txt('#laterNote');
    need([...w.amounts,'Month '+w.prior,'Month '+(w.prior+1)].every(v=>explain.includes(v)),'qualifying gain '+w.choice,explain);
    clip('wait '+w.choice,'#waitMetrics>div,#waitMetrics strong,#waitMetrics span,#laterNote,#rate button');
    tests.wait++;
  }
  for(const [k,a] of Object.entries(histories)){
    for(const key of ['rule','period','fee'])toggle(key,a[key]);
    need([a.price,a.title,a.last,'Aug 2025'].every(x=>txt('#terms').includes(x)),'terms '+k);
    eq(many('#totals strong').map(e=>e.textContent),a.totals,'totals '+k);
    need(txt('#totals').includes(a.net)&&txt('#totals').includes(a.losses+' losing months'),'net and loss '+k);
    need(a.text.every(x=>txt('#takeaway').includes(x)),'message '+k,txt('#takeaway'));
    need(a.risk.every(x=>txt('#risk').includes(x)),'risk '+k,txt('#risk'));
    need(a.alt.every(x=>txt('#resultsLive').includes(x)&&q('#evidencePlot').getAttribute('aria-label').includes(x)),'history accessibility '+k);
    for(let j=0;j<2;j++)eq(many('#resultsGrid tbody tr').map(tr=>tr.children[j+1].textContent),a.stats[j],'paired summary '+k+' '+j);
    const table=many('#book tbody tr').map(row=>[row.children[0].textContent,...Array.from(row.querySelectorAll('td')).flatMap(td=>[td.firstChild.textContent,td.lastChild.textContent])]);
    eq(table,a.monthly,'monthly outcomes '+k);
    const svg=plot('evidencePlot',a.paths,k);
    const labels=Array.from(svg.querySelectorAll('text')).map(el=>el.textContent).filter(t=>!t.startsWith('$'));
    need(labels[0]==='Start'&&labels.at(-1)===a.last.replace(' 20',' ’'),'chart dates '+k,labels);
    clip('ledger '+k,'#terms,#totals strong,#totals div,#takeaway,#risk,table,td,th,#resultsGrid,#book,#fee,#period,#rule,#resultsGrid th');
    tests.history++;tests.table+=table.length;
  }
  return {width,tests,faults,warnings};
}
async function run(browser){
 const context=await browser.newContext({viewport:{width:390,height:844},hasTouch:true,colorScheme:'dark',offline:true,
    locale:'en-US',timezoneId:'America/Los_Angeles',serviceWorkers:'block',reducedMotion:'reduce'});
 await context.route('**/*',route=>{
   if(route.request().method()==='GET'&&route.request().url().split('#')[0]===url){output.permittedRequests++;return route.continue();}
   output.blockedRequests++;return route.abort();
 });
 const p=await context.newPage();p.setDefaultTimeout(5000);
 p.on('console',m=>{if(m.type()==='error')output.browserErrors++});
 p.on('pageerror',()=>output.browserErrors++);
 await p.goto(url);await p.evaluate(()=>document.fonts.ready);
 const shot=async label=>{
   if(!full)return;
   await p.evaluate(()=>scrollTo(0,0));
   const image=await p.screenshot({fullPage:true,animations:'disabled'}),n=stem+'-'+label+'.png',f=path.join(dir,n);
   if(!fs.existsSync(f))fs.writeFileSync(f,image,{flag:'wx'});
   output.shots.push({name:n,sha256:hash(get(f))});
 };
 const selected=()=>p.evaluate(()=>['years','action','rate','rule','period','fee'].map(n=>document.querySelector('#'+n+' [aria-pressed=true]').dataset.choice));
 verify(same(await selected(),['1','keep','1','mix','year','standard']),'defaults');
 const links=await p.locator('a').evaluateAll(nodes=>nodes.map(el=>({label:el.textContent.trim().slice(0,50),href:el.getAttribute('href')})));
 for(const link of links){
   const target=new URL(link.href,url);
   const f=target.protocol==='file:'?fileURLToPath(target):'';
   const safe=[lab,path.join(root,'outputs/Pip-Strategies'),path.join(root,'outputs/Pip-Checks')].some(base=>f.startsWith(base+path.sep));
   const exists=safe&&fs.existsSync(f)&&fs.statSync(f).isFile();
   const fragment=!target.hash||(exists&&get(f).toString('utf8').includes('id="'+target.hash.slice(1)+'"'));
   verify(exists&&fragment,'link '+link.href);output.links.push({...link,exists,fragment});
 }
 await shot('opening-390');
 await p.keyboard.press('Tab');verify(await p.evaluate(()=>document.activeElement.id)==='skip','skip first');
 await p.keyboard.press('Enter');verify(await p.evaluate(()=>location.hash==='#horizon'),'skip target');
 await p.keyboard.press('Tab');verify(await p.evaluate(()=>document.activeElement.parentNode.id)==='years','tab from skip');
 const tabs=['years','action','rate','rule','period','fee'];
 for(const [i,name] of tabs.entries()){
    const btns=p.locator('#'+name+' button');
    for(let j=0;j<await btns.count();j++){
      const btn=btns.nth(j);await btn.focus();await p.keyboard.press(j%2?'Enter':'Space');
      verify((await selected())[i]===await btn.getAttribute('data-choice'),'key '+name+' '+j);
      output.keyboard.push([name,j]);
    }
 }
 const slider=p.locator('#point');await slider.focus();await p.keyboard.press('End');
 verify(await slider.inputValue()==='120','End month');
 await p.keyboard.press('ArrowLeft');verify(await slider.inputValue()==='119','ArrowLeft month');
 await p.keyboard.press('Home');verify(await slider.inputValue()==='1','Home month');
 await slider.scrollIntoViewIfNeeded();const sb=await slider.boundingBox();
 for(const [x,aim]of [[sb.x+sb.width-1,'120'],[sb.x+1,'1']]){
   await p.touchscreen.tap(x,sb.y+sb.height/2);verify(await slider.inputValue()===aim,'touch '+aim);
 }
 for(const [i,name] of tabs.entries()){
   const btn=p.locator('#'+name+' button').first();
   await btn.tap();verify((await selected())[i]===await btn.getAttribute('data-choice'),'touch '+name);
 }
 await p.evaluate(()=>document.querySelectorAll('details').forEach(e=>e.open=true));
 const widths=full?[320,330,350,351,360,375,380,381,390,407,408,441,480,540,541,580,620,640,680,700,710,711,750,768,800,810,811,880,920,940,960,980,986,987,1024,1280,1440]:[320,390,768,1440];
 for(const width of widths){
   await p.setViewportSize({width,height:width<540?844:960});
   const a=await p.evaluate(matrix,{goals,waits,histories,allPoints:[390,1440].includes(width)});
   output.layouts.push(a);
   verify(!a.faults.length,'layout '+width);
   if([320,1440].includes(width)){
     await p.evaluate(()=>document.querySelectorAll('details').forEach(e=>e.open=!!e.querySelector('#book')));
     await shot('ten-year-'+width);
     await p.evaluate(()=>document.querySelectorAll('details').forEach(e=>e.open=true));
   }
 }
 await p.evaluate(()=>document.querySelectorAll('details').forEach(e=>e.open=false));
 for(const width of [320,390,768,1440]){
   await p.setViewportSize({width,height:width<540?844:960});
   const targets=await p.locator('nav a[href^="#"]:visible').evaluateAll(ns=>ns.map(e=>e.hash));
   for(const selector of targets){
     await p.locator('nav a[href="'+selector+'"]').click();
     await p.waitForFunction(h=>location.hash===h,selector);
     const rect=await p.locator(selector).boundingBox();
     verify(rect.y>=-1&&rect.y<(width<540?844:960),'nav '+width+' '+selector);
     output.navigation.push([width,selector]);
   }
 }
 await p.emulateMedia({forcedColors:'active'});
 await p.keyboard.press('Tab');
 for(const group of tabs){
   const on=p.locator('#'+group+' [aria-pressed=true]'),off=p.locator('#'+group+' [aria-pressed=false]').first();
   await on.scrollIntoViewIfNeeded();await off.focus();
   const signature=()=>on.evaluate(e=>{
     const s=getComputedStyle(e);
     return [s.outlineColor,s.outlineStyle,s.outlineWidth,s.outlineOffset,s.borderWidth,s.textDecorationLine,s.boxShadow];
   });
   const inactive=await signature();await on.focus();const active=await signature();
   const visible=await on.evaluate(e=>e.matches(':focus-visible'));
   output.forced.push({group,inactive,active,visible});
   if(same(inactive,active)||!visible)output.warnings.push('inspect forced colors for '+group);
 }
 verify(output.browserErrors===0&&output.blockedRequests===0,'browser activity');
 await context.close();
}
withBrowser(async browser=>{
  output.chromium=browser.version();
  await run(browser);
  const payload=JSON.stringify(output,null,2)+'\n',f=path.join(dir,stem+'.json');
  if(fs.existsSync(f)){
    if(get(f).toString('utf8')!==payload)throw Error('Prior evidence differs. Preserve both versions.');
  }else fs.writeFileSync(f,payload,{flag:'wx'});
  console.log(JSON.stringify({stage:digest,report:hash(Buffer.from(payload)),errors:output.errors,warnings:output.warnings,
    links:output.links.length,layouts:output.layouts.length,example:output.layouts.flatMap(w=>w.faults).slice(0,4)}));
  if(output.errors.length)process.exitCode=1;
}).catch(e=>{console.error(e.message.slice(0,460));process.exitCode=2;});
