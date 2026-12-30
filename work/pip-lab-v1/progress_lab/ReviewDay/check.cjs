// Read a hash-stamped preview or explicitly named local public page. No app session.
'use strict';
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {pathToFileURL,fileURLToPath}=require('node:url'),{isDeepStrictEqual:same}=require('node:util');
const {withBrowser}=require('../../../pip-next-lab/lab.cjs');
const dir=path.resolve(__dirname,'../../teams/progress_review'),lab=path.resolve(dir,'../..'),root=path.resolve(lab,'../..');
const get=f=>fs.readFileSync(f),hash=b=>crypto.createHash('sha256').update(b).digest('hex');
const valid=process.argv[2]?.match(/^(?:View-)?([a-f0-9]{12})(?:\.html)?$/),release=process.argv.includes('--released');
if(!valid)throw Error('Use the twelve hex digits of the preview or release digest.');
const id=valid[1],full=process.argv.includes('--full'),name=release?process.argv[process.argv.indexOf('--released')+1]:null;
if(release&&!/^[A-Za-z0-9_-]+\.html$/.test(name))throw Error('Use a simple local HTML page name');
const file=release?path.join(root,'outputs/Pip-Strategies',name):path.join(lab,'progress_lab','View-'+id+'.html');
const url=pathToFileURL(file).href;
const code=get(file),digest=hash(code),html=code.toString('utf8').replace(/\r\n?/g,'\n');
if(!digest.startsWith(id))throw Error('Incorrect digest');
const stem='Day-'+(release?'Released-':'View-')+id+(full?'-full':'-quick');
const output={sha256:digest,checker:hash(get(__filename)),full,release,source:{},links:[],errors:[],warnings:[],
  browserErrors:0,blockedRequests:0,permittedRequests:0,layouts:[],keyboard:[],navigation:[],shots:[],forced:[]};
const verify=(ok,why)=>{if(!ok)output.errors.push(why)};
function data(f){
  const b=get(path.join(dir,f));output.source[f]=hash(b);return JSON.parse(b);
}
// The full report adds four published day pages outside the earlier preview roots.
const baseline=hash(get(path.join(dir,'check.cjs')));
verify(baseline==='5e3b140cd52d80bc237271f95b8a093c4c1b0a1f8f0ae2bcf1ee8f485d9a17db','different original checker');
const sourceBytes=get(path.join(lab,'progress_lab/Sources-1b86bffc1414.json'));
const inventory=hash(sourceBytes),stage=JSON.parse(sourceBytes);
verify(inventory==='deb2c278b4e5f1ec8e25bd29ae576707232430f656c377d7dbcb2217eebd35b1','different source inventory');
verify(stage.mode==='full'&&(release||stage.stage===digest),'different full stage');
const day=new Map(['Start','Guide','TradeChecks','Approvals'].map(n=>{
 const name='outputs/Pip-Day/'+n+'.html';
 return [path.join(root,name),{name,expected:stage.inputs[name]}];
}));
output.baseline=baseline;output.inventory=inventory;output.day=[];
const H=data('History.json'),S=data('Scale.json'),R=data('Reference.json');
for(const r of [H,S])for(const [f,sig] of Object.entries(r.sources))
  verify(hash(get(path.join(dir,'..',f)))===sig,'source altered '+f);
const js=html.match(/<script>([\s\S]*?)<\/script>/)[1];
const csp=crypto.createHash('sha256').update(js).digest('base64');
verify(html.includes("script-src 'sha256-"+csp+"'")&&html.includes("connect-src 'none'")&&html.includes("default-src 'none'"),'CSP');
const stored=JSON.parse(js.match(/^const records=(\{.*\});/m)[1]);
verify(Object.keys(stored.tests).length===52&&same(stored.names,H.method_names),'history inventory');
const money4=n=>n===null?'Unknown':'$'+(Math.floor((n+50)/100)/10000).toFixed(4);
const money2=(n,sign=true)=> (n<0?'−':n>0&&sign?'+':'')+'$'+(Math.abs(n)/1e6).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
const months=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sept','Oct','Nov','Dec'];
const printDate=iso=>{
  const [year,m,d]=iso.split('-');
  return (d?Number(d)+' ':'')+months[Number(m)-1]+' '+year;
};
const histories={};
for(const [k,h] of Object.entries(H.histories)){
  const a=h.data;
  verify(same(a,stored.tests[k]),'record '+k);
  const [market,m,window]=k.split('|');
  const range=market==='majors'?(window==='later'?'Feb – Jul 2026':'Aug 2025 – Jan 2026'):
                              (window==='later'?'Jun – Nov 2026':'Dec 2025 – May 2026');
  histories[k]={market,m,window,range:range+' · UTC',name:h.label,metrics:[a.peak,a.end,a.hold_sol].map(money4),
           time:printDate(h.peak_date),sales:a.n,missing:a.end===null,canceled:a.canceled>0,numeric:[8000000,a.peak,a.end]};
}
const scaled={};
for(const [cost,v] of Object.entries(S.rates)){
  const g=v.stats.descriptive_16;
  const desc={lower:'0.10% plus $0.00031',standard:'0.20% plus $0.0031',higher:'0.50% plus $0.0062'}[cost];
  const raw=v.blocks.map(block=>block.months.map(({month,net,sales})=>({month,net,sales})));
  verify(same(raw,stored.scaled[cost]),'cost data '+cost);
  scaled[cost]={desc,losses:g.losses,met:g.at_least_4000,small:g.at_least_400,
    avg:money2(g.mean_fraction[0]/g.mean_fraction[1]),median:money2(g.median_fraction[0]/g.median_fraction[1]),
    best:money2(g.best,false),without:money2(Math.abs(g.without_best),false),which:g.without_best<0?'loss':'gain',
    blocks:raw.map(group=>({total:money2(group.reduce((a,b)=>a+b.net,0)),
             list:group.map(row=>[printDate(row.month),money2(row.net),row.net>0?'teal':'rose'])}))};
}
const stake=R.tickets.map(([n,cents,num,den,pct])=>({n,after:'$'+(cents/100).toFixed(2),required:pct.replace(/\B(?=(\d{3})+\.)/g,',')+'%',
       pct:(Math.floor((n*100+4)/8)/100).toFixed(2)+'%'}));
const days=R.net_whole_account_daily.map(v=>[String(v.days),v.approximate_pct+'%']);
const steady=R.net_whole_account_monthly.map(v=>[v.net_monthly_pct+'% net per month',v.first_whole_day.toLocaleString('en-US')+' days']);
function measure({histories,scaled,stake,days,steady,edges}){
 const q=s=>document.querySelector(s),all=s=>Array.from(document.querySelectorAll(s)),txt=s=>q(s)?.textContent.trim();
 const faults=[],warnings=[],width=innerWidth;
 const test=(ok,msg,actual)=>{if(!ok)faults.push({msg,actual})};
 const eq=(a,b,msg)=>test(JSON.stringify(a)===JSON.stringify(b),msg,{a,b});
 const group=(name)=>all('#'+name+' [aria-pressed=true]').map(b=>b.dataset.choice).join('|');
 const tap=(name,id)=>q('#'+name+' [data-choice="'+id+'"]').click();
 const set=(name,id)=>{if(group(name)!==id)tap(name,id)};
 const sel=q('#method'),slider=q('#stake');
 const clip=(label,selectors)=>{
   const items=[];
   for(const e of all(selectors)){
     if(!e.clientWidth||e.closest('.sr')||!e.getClientRects().length)continue;
     const rect=e.getBoundingClientRect();
     if(e.scrollWidth>e.clientWidth+1||rect.left<-1||rect.right>innerWidth+1)items.push([e.id||e.className||e.tagName,e.clientWidth,e.scrollWidth]);
   }
   if(document.documentElement.scrollWidth>innerWidth)items.push('page');
   test(items.length===0,'clipped '+label,items);
 };
 const view=s=>q(s).getBoundingClientRect();
 const pick=key=>{
   const a=histories[key];
   set('market',a.market);set('when',a.window);
   if(sel.value!==a.m){sel.value=a.m;sel.dispatchEvent(new Event('change',{bubbles:true}));}
 };
 const selected=()=>[group('market'),sel.value,group('when')].join('|');
 const snapshot=()=>['#strategy','#date','#metrics','#message','#historyLive'].map(txt).join('|');
 eq(all('#steady div').map(el=>[el.children[0].textContent,el.children[1].textContent]),steady,'monthly equivalent days');
 clip('static','header,nav,.bar,.heading,.seg,.panel,.shelf a,.shelf strong,.shelf span,.notes article,.space,.measure,.summary,.marks,.tag,.intro,h2,h3,summary,details p,pre');
 const meter=view('.meter').width;
 for(const a of stake){
   slider.value=a.n;slider.dispatchEvent(new Event('input',{bubbles:true}));
   eq([txt('#unit'),txt('#outcome')],[a.n+'¢',a.after],'ticket '+a.n);
   test(txt('#overall').includes(a.pct)&&txt('#meaning').includes(a.required)&&txt('#meaning').includes(a.n+'¢'),'percent '+a.n,txt('#meaning'));
   test(slider.getAttribute('aria-valuetext').includes(a.n+' cents')&&txt('#moneyLive').includes(a.after)&&txt('#moneyLive').includes(a.required),'live amount '+a.n);
   test(Math.abs(view('.meter b').width-meter/2)<0.05&&Math.abs(view('#extra').width-meter*a.n/1600)<0.05,'meter scale '+a.n);
 }
 for(const [k,v] of days){
   tap('days',k);
   test(group('days')===k&&txt('#daily').includes(v)&&txt('#pace').includes(k+' days')&&txt('#dayLive').includes(v),'deadline '+k);
 }
 const snapshots={},coverage={priced:0,missing:0,canceled:0},ids=Object.keys(histories);
 const ctx=document.createElement('canvas').getContext('2d'),style=getComputedStyle(sel);
 ctx.font=style.font;
 for(const k of ids){
   pick(k);
   const a=histories[k];
   eq([selected(),txt('#date'),txt('#strategy'),sel.selectedOptions[0].textContent],[k,a.range,a.name,a.name],'history '+k);
   const cards=all('#metrics>div');
   eq(cards.map(e=>e.querySelector('strong').textContent),a.metrics,'metrics '+k);
   eq(cards[0].lastElementChild.textContent,a.time,'high date '+k);
   const message=txt('#message'),live=txt('#historyLive');
   test(a.metrics.slice(0,2).every(v=>live.includes(v))&&live.includes(a.name)&&live.includes(a.range),'history announcement '+k);
   test(a.canceled===message.toLowerCase().includes('canceled'),'canceled '+k,message);
   if(a.canceled)coverage.canceled++;
   if(a.missing){
     coverage.missing++;
     test(cards[0].firstElementChild.textContent.includes('gap')&&message.includes(a.sales+' sales')&&txt('.hole').includes('No closing'),'missing '+k);
   }else{
     coverage.priced++;
     test(cards[1].lastElementChild.textContent.includes(a.sales+' priced sales')&&!q('.hole')&&message.includes('$16'),'priced '+k);
   }
   const tracks=all('#comparison .track');test(tracks.length===3,'three bars '+k);
   for(let i=0;i<3;i++){
     const bar=tracks[i].querySelector('i'),v=a.numeric[i];
     if(v==null)test(!bar,'missing as empty '+k);
     else{
       const box=tracks[i].getBoundingClientRect(),b=bar.getBoundingClientRect();
       test(Math.abs(b.width-box.width*v/16000000)<.06&&Math.abs(b.left-box.left)<.1,'graph '+k);
       test(bar.classList.contains(v===8000000?'light':v>8000000?'teal':'rose'),'chart sign '+k);
     }
   }
   clip(k,'#metrics div,#metrics strong,#metrics span,#message,.infoRow,#strategy,.options .seg,#date,#count,#comparison,.hole');
   const need=ctx.measureText(a.name).width+parseFloat(style.paddingLeft)+parseFloat(style.paddingRight)+20;
   if(need>sel.clientWidth+1)warnings.push(['strategy text',k,need,sel.clientWidth]);
   snapshots[k]=snapshot();
 }
 let changes=0;
 if(edges){
   const graph=ids.map(x=>ids.flatMap((y,j)=>x.split('|').filter((s,i)=>y.split('|')[i]!==s).length===1?[j]:[]));
   const stack=[ids.indexOf(selected())],walk=[];
   while(stack.length){
     const edges=graph[stack.at(-1)];
     if(edges.length)stack.push(edges.pop());else walk.push(stack.pop());
   }
   for(const n of walk.reverse().slice(1)){
     const key=ids[n];pick(key);changes++;
     test(key===selected()&&snapshot()===snapshots[key],'stale history '+key);
   }
 }
 for(const [k,r] of Object.entries(scaled)){
   tap('cost',k);
   eq(group('cost'),k,'fee switch');
   test(txt('#tariff').includes(r.desc)&&txt('#tariff').includes('10%'),'cost '+k,txt('#tariff'));
   const values=all('#scaled strong').map(e=>e.textContent);
   eq(values,[r.avg,r.median,r.met+' / 16'],'statistics '+k);
   test(txt('#scaled').includes(r.losses+' losing months')&&txt('#scaled').includes(r.small+' months earned at least $400'),'counts '+k);
   const sets=all('#calendars section');
   eq(sets.length,3,'three reset blocks');
   sets.forEach((el,i)=>{
     eq(Array.from(el.querySelectorAll('li'),item=>[item.children[0].textContent,item.children[1].textContent,item.children[1].className]),r.blocks[i].list,k+' month list '+i);
     eq(el.querySelector('.space b').textContent,r.blocks[i].total,k+' block net '+i);
     test(el.querySelector('h4').textContent.includes(r.blocks[i].list.length+' months'),'block labels');
   });
   test([r.best,r.without,r.which].every(v=>txt('#best').includes(v)),'best omission '+k,txt('#best'));
   test([r.desc,r.avg,r.met+' months'].every(v=>txt('#scaleLive').includes(v)),'cost announcement '+k);
   clip('cost '+k,'#scaled div,#scaled strong,#scaled span,.calendars,.calendars section,.calendars li,.calendars .space,.calendars h4,#best,#tariff');
 }
 return {width,coverage,stake:stake.length,days:days.length,monthly:steady.length,history:ids.length,changes,
         cost:Object.keys(scaled).length,calendarRows:48,faults,warnings};
}
async function run(browser){
 const context=await browser.newContext({viewport:{width:390,height:844},colorScheme:'dark',serviceWorkers:'block',offline:true,
          locale:'en-US',timezoneId:'America/Los_Angeles',hasTouch:true,reducedMotion:'reduce'});
 await context.route('**/*',route=>{
   if(route.request().url().split('#')[0]===url&&route.request().method()==='GET'){output.permittedRequests++;return route.continue();}
   output.blockedRequests++;return route.abort();
 });
 const p=await context.newPage();p.setDefaultTimeout(5000);
 p.on('console',m=>{if(m.type()==='error')output.browserErrors++;});p.on('pageerror',()=>output.browserErrors++);
 await p.goto(url);await p.evaluate(()=>document.fonts.ready);
 const shot=async label=>{
   if(!full)return;
   await p.evaluate(()=>scrollTo(0,0));
   const image=await p.screenshot({fullPage:true,animations:'disabled'}),n=stem+'-'+label+'.png',f=path.join(dir,n);
   if(!fs.existsSync(f))fs.writeFileSync(f,image,{flag:'wx'});
   output.shots.push({name:n,sha256:hash(get(f))});
 };
 const state=()=>p.evaluate(()=>['stake','days','market','when','method','cost'].map(id=>{
   const el=document.getElementById(id);
   return el.value??el.querySelector('[aria-pressed=true]').dataset.choice;
 }));
 verify(same(await state(),['62','3','majors','later','growth','standard']),'defaults');
 const base=await p.locator('#count').innerText();
 verify(['$8.9613','Long hold','broad','52','47','5','No observed sale'].every(v=>base.includes(v)),'summary');
 const ctx=await p.locator('#context').innerText();
 verify(['660','186','62¢','105','72','$10','40,937'].every(x=>ctx.includes(x)),'context');
 const links=await p.locator('a').evaluateAll(nodes=>nodes.map(el=>({label:el.textContent.trim().slice(0,54),href:el.getAttribute('href')})));
 for(const item of links){
   const target=new URL(item.href,url);
   const f=target.protocol==='file:'?fileURLToPath(target):'';
   const record=day.get(f);
   let dayMatch=false;
   if(record&&fs.existsSync(f)&&fs.lstatSync(f).isFile()&&fs.realpathSync.native(f)===f){
     const actual=hash(get(f));
     dayMatch=actual===record.expected&&!target.search&&!target.hash;
     verify(dayMatch,'different day page '+record.name);
     output.day.push({name:record.name,expected:record.expected,actual});
   }
   const safe=dayMatch||[lab,path.join(root,'outputs/Pip-Strategies'),path.join(root,'outputs/Pip-Checks')].some(base=>f.startsWith(base+path.sep));
   const exists=safe&&fs.existsSync(f)&&fs.statSync(f).isFile();
   const internal=f===file;
   let fragment=!target.hash;
   if(exists&&target.hash){
     const body=internal?html:get(f).toString('utf8');
     const part=decodeURIComponent(target.hash.slice(1));
     fragment=body.includes('id="'+part+'"')||body.includes("id='"+part+"'")||
       (part==='bees'&&body.includes('bees')&&body.includes('location.hash'));
   }
   verify(exists&&fragment,'link '+item.href);
   output.links.push({...item,exists,fragment,internal});
 }
 verify(output.day.length===4&&new Set(output.day.map(x=>x.name)).size===4,'four distinct day pages');
 await shot('initial-390');
 await p.keyboard.press('Tab');verify(await p.evaluate(()=>document.activeElement.id)==='skip','skip first');
 await p.keyboard.press('Enter');verify(await p.evaluate(()=>document.activeElement.id)==='questions','skip target');
 await p.keyboard.press('Tab');verify(await p.evaluate(()=>document.activeElement.id)==='stake','keyboard to stake');
 await p.keyboard.press('Home');
 for(const t of stake){
   if(t.n!==42)await p.keyboard.press('ArrowRight');
   const v=await p.locator('#outcome').textContent();
   verify(v===t.after,'key stake '+t.n);
 }
 output.keyboard.push('All 39 stake positions via Home and ArrowRight');
 await p.keyboard.press('Tab');
 for(const [j,[n,rate]]of days.entries()){
   if(j)await p.keyboard.press('Tab');
   await p.keyboard.press(j%2?'Space':'Enter');
   verify((await state())[1]===n&&(await p.locator('#daily').textContent()).includes(rate),'keyboard deadline '+n);
 }
 output.keyboard.push('All 5 deadlines with Tab and Space or Enter');
 await p.locator('#method').focus();await p.keyboard.press('Home');
 for(let j=0;j<=12;j++){
   if(j)await p.keyboard.press('ArrowDown');
   verify((await state())[4]===(j===0?'growth':String(j)),'keyboard method '+j);
 }
 output.keyboard.push('All 13 strategies via Home and ArrowDown');
 for(const [selector,index,val] of [['market',2,'solana'],['when',3,'validation'],['cost',5,'higher']]){
   const btn=p.locator('#'+selector+' [data-choice='+val+']');await btn.tap();
   verify((await state())[index]===val,'touch '+selector);
 }
 await p.locator('#stake').scrollIntoViewIfNeeded();const sb=await p.locator('#stake').boundingBox();
 for(const [x,value]of [[sb.x+1,'42'],[sb.x+sb.width-1,'80']]){
   await p.touchscreen.tap(x,sb.y+sb.height/2);verify((await state())[0]===value,'touch '+value);
 }
 await p.locator('#history details summary').tap();
 await p.locator('details.sources>summary').tap();
 await p.locator('details.sources details>summary').tap();
 verify(await p.locator('details[open]').count()>=3,'details accessible');
 const widths=full?[320,330,350,351,360,361,375,390,407,408,445,480,540,541,600,688,689,710,711,768,780,781,810,811,880,920,921,986,987,1024,1280,1440]:[320,390,768,1440];
 for(const width of widths){
   await p.setViewportSize({width,height:width<540?844:960});
   const edges=[390,1440].includes(width);
   const out=await p.evaluate(measure,{stake,days,steady,histories,scaled,edges});
   verify(!out.faults.length,'measure '+width);
   if(out.warnings.length)output.warnings.push('text width '+width);
   verify(same(out.coverage,{priced:47,missing:5,canceled:2})&&out.changes===(edges?728:0),'totals '+width);
   output.layouts.push(out);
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
   await p.locator('#library a[href="#questions"]').click();
   await p.waitForFunction(()=>location.hash==='#questions');
   await p.goBack();
   verify(await p.evaluate(()=>location.hash===document.querySelector('nav a[href^="#"]:last-of-type')?.hash||['#history','#larger','#library'].includes(location.hash)),'back '+width);
 }
 await p.setViewportSize({width:320,height:844});
 await p.locator('#method').selectOption('1');await p.locator('#market [data-choice=solana]').click();await p.locator('#when [data-choice=later]').click();
 await shot('gap-320');
 await p.setViewportSize({width:1440,height:960});
 await p.locator('#method').selectOption('10');await p.locator('#market [data-choice=majors]').click();await p.locator('#when [data-choice=validation]').click();
 await p.locator('#cost [data-choice=standard]').click();await shot('peak-1440');
 await p.emulateMedia({forcedColors:'active'});
 await p.keyboard.press('Tab');
 for(const group of ['days','when','market','cost']){
   const on=p.locator('#'+group+' [aria-pressed=true]'),off=p.locator('#'+group+' [aria-pressed=false]').first();
   await on.scrollIntoViewIfNeeded();await off.focus();
   const focusSignature=()=>on.evaluate(e=>{
     const css=getComputedStyle(e);
     return [css.outlineColor,css.outlineStyle,css.outlineWidth,css.outlineOffset,css.borderWidth,css.textDecorationLine,css.boxShadow];
   });
   const initial=await focusSignature();await on.focus();const focus=await focusSignature();
   const visible=await on.evaluate(e=>e.matches(':focus-visible'));
   output.forced.push({group,initial,focus,visible});
   if(same(initial,focus)||!visible)output.warnings.push('inspect forced colors for '+group);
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
