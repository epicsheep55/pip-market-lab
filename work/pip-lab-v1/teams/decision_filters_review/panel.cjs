// Fast local recheck. Keep all receipts under this review folder, one per HTML digest.
'use strict';
const fs = require('node:fs'), path = require('node:path'), crypto = require('node:crypto');
const {pathToFileURL,fileURLToPath} = require('node:url');
const {withBrowser} = require('../../../pip-next-lab/lab.cjs');
const input = process.argv[2] || '', full = process.argv.includes('--full');
const id = input.match(/^(?:Lab-)?([0-9a-f]{12})(?:\.html)?$/)?.[1];
if(!id)throw Error('Give the 12 hex digits of the local Lab preview.');
const here = __dirname, studio = path.resolve(here,'../../decision_lab');
const file = path.join(studio,'Lab-'+id+'.html'), url = pathToFileURL(file).href;
const read = p=>fs.readFileSync(p);
const hash = p=>crypto.createHash('sha256').update(read(p)).digest('hex');
const local = name=>path.join(here,name);
const reference = JSON.parse(read(local('Reference.json')));
const match = JSON.parse(read(local('Match.json')));
const title = 'Review-'+id+(full?'-full':'-quick');
const result = {stage:hash(file),reviewer:hash(__filename),full,source:hash(local('Reference.json')),match:hash(local('Match.json')),
  section:'Fourth experiment only',requests:0,unexpected:0,consoleErrors:0,links:[],screens:[],failures:[],copy:[],
  matrices:[],directedChanges:[],interactions:[],forced:[]};
const check = (ok,why)=>{if(!ok)result.failures.push(why)};
if (!result.stage.startsWith(id))throw Error('Filename and digest disagree');
for(const [source,expected] of Object.entries(reference.sha256))
  if(hash(path.resolve(here,'..',source))!==expected)throw Error('Changed source '+source);
for(const [source,expected] of Object.entries(match.sha256))
  if(hash(local(source))!==expected)throw Error('Changed comparison '+source);
const documentText = read(file).toString('utf8').replace(/\r\n?/g,'\n');
const script = documentText.match(/<script>([\s\S]+?)<\/script>/)[1];
const csp = crypto.createHash('sha256').update(script).digest('base64');
check(documentText.includes("script-src 'sha256-"+csp+"'")&&documentText.includes("connect-src 'none'"),'security policy');
// Compare decimal strings before rounding. Values are in millionths of a dollar.
function toScaled(x){
  const str=String(x),[integer,decimal='']=str.replace(/^-/,'').split('.');
  const n=Number(integer)*10000+Number((decimal+'0000').slice(0,4));
  if(!Number.isSafeInteger(n)||/[1-9]/.test(decimal.slice(4)))throw Error('Unexpected precision');
  return str.startsWith('-')?-n:n;
}
function cents(x){
  const v=toScaled(x),hundredths=Math.floor((Math.abs(v)+500000)/1000000);
  return (v>0?'+':v<0?'−':'')+(v&&hundredths===0?'<0.01':(hundredths/100).toFixed(2))+'¢';
}
const formatUSD = x=>'$'+(Math.floor((8000000+x+50)/100)/10000).toFixed(4);
const dates = {majors:{validation:'Aug 2025 – Jan 2026',later:'Feb – Jul 2026'},
               solana:{validation:'Dec 2025 – May 2026',later:'Jun – Nov 2026'}};
const expected = {};
for(const [key,row] of Object.entries(reference.combinations)){
  const totals=reference.summary[row.period];
  const t=expected[key]={name:row.name,rule:row.rule,basket:row.group,period:row.period,closed:row.closed,
    dates:dates[row.group][row.period],reason:row.exclusion,total:totals.strict,floor:totals.higher_bound.eligible,cards:[],bounds:[]};
  if(!row.strict)continue;
  t.controls=[cents(row.standard_original),formatUSD(row.standard_original),cents(row.standard_sol),'0.00¢'];
  for(const [code,kind,name] of [['week','week','Stronger weeks'],['five','memory','Last five']]){
    const v=row[kind];
    t.cards.push({code,name,count:v.retained_closed,net:cents(v.standard),
      vals:[cents(v.random_micro),v.retained_closed?cents(v.selection_micro):'No choice',cents(v.without_best),cents(v.higher)]});
  }
  if(row.turnover){
    const v=row.turnover.standard;
    t.cards.push({code:'turn',name:'Turnover',count:v.filtered_closed,net:cents(v.filtered_net),
      vals:[cents(v.price_change),cents(v.saved_charges),cents(v.without_best),cents(row.turnover.higher.filtered_net)]});
  }
  for(const cost of ['standard','higher']){
    const v=row.hindsight[cost];
    t.bounds.push({cost,net:v.best_net==null?'Too few sales':cents(v.best_net),count:v.best_count,max:v.maximum_profitable_count});
  }
}
function matrix({expected,edges}){
  const q=s=>document.querySelector(s), many=s=>Array.from(document.querySelectorAll(s));
  const txt=s=>q(s)?.textContent.trim()??'absent';
  const f=q('#filterRule'), width=innerWidth, faults=[], map={}, exclusions={}, tiny=[];
  const key=()=>[q('#filterGroup [aria-pressed=true]').dataset.v,f.value,q('#filterTime [aria-pressed=true]').dataset.v].join('|');
  const goto=label=>{
    const [group,rule,time]=label.split('|');
    if(group!==q('#filterGroup [aria-pressed=true]').dataset.v)q('#filterGroup [data-v="'+group+'"]').click();
    if(time!==q('#filterTime [aria-pressed=true]').dataset.v)q('#filterTime [data-v="'+time+'"]').click();
    if(rule!==f.value){f.value=rule;f.dispatchEvent(new Event('change',{bubbles:true}));}
  };
  const status=()=>['#dates','#priced','#answers','#foresight'].map(txt).join('|');
  let n=0,cardCount=0,bounds=0,unavailable=0,empty=0,overflow=0,changes=0,smallest=Infinity;
  const padded=v=>Number.parseFloat(v)||0;
  for(const [label,a] of Object.entries(expected)){
    goto(label);n++;
    const require=(ok,msg,got)=>{if(!ok)faults.push({label,msg,got});};
    const same=(values,targets,msg)=>require(JSON.stringify(values)===JSON.stringify(targets),msg,values);
    require(key()===label&&f.selectedOptions[0]?.textContent===a.name,'selected rule',key());
    require(many('#filterGroup [aria-pressed=true]').length===1&&many('#filterTime [aria-pressed=true]').length===1,'pressed count');
    require(txt('#dates')===a.dates+' · UTC','UTC period',txt('#dates'));
    require(txt('#priced')===a.closed+' completed sales','sales count',txt('#priced'));
    const whole=txt('#foresight .whole');
    require(whole.includes(a.total+' of 24')&&whole.includes(a.floor+' had at least 100')&&whole.includes('None'),'coverage',whole);
    const announce=txt('#announce');
    require(announce.includes(a.name)&&announce.includes(a.dates),'live study',announce);
    if(a.reason){
      unavailable++;
      require(!q('.baseResults')&&!q('.forecast')&&!q('.filterCard'),'stale figures');
      const phrase=a.reason==='canceled'?'One canceled purchase':'Missing sale price';
      require(txt('#answers').includes(phrase)&&announce.includes(phrase),'exclusion',txt('#answers'));
      exclusions[label]=txt('#answers');
    }else{
      require(!q('#answers .missing'),'stale exclusion');
      same(many('.baseResults strong').map(x=>x.textContent),a.controls,'control values');
      require(many('.filterCard').length===a.cards.length,'filter count');
      for(const card of a.cards){
        const sel='#pick-'+card.code;
        cardCount++;
        const prefix=card.code==='turn'?card.count+' sales':card.count+' of '+a.closed+' sales';
        require(txt(sel+' .label').startsWith(prefix),'exposure '+card.code,txt(sel+' .label'));
        require(txt(sel+' h3')===card.name,'title '+card.code);
        require(txt(sel+' .filterChange')===card.net&&announce.includes(card.net),'change '+card.code,txt(sel+' .filterChange'));
        same(many(sel+' dd').map(x=>x.textContent),card.vals,'ledger '+card.code);
        if(card.count===0){
          empty++;
          require(txt(sel+' .filterNote').toLowerCase().includes('cash'),'idle text');
        }
      }
      for(const node of many('#answers .gain,#answers .loss,#foresight .gain,#foresight .loss')){
        require(node.textContent.startsWith(node.classList.contains('gain')?'+':'−'),'tone and sign',node.textContent);
      }
      const boxes=many('.forecast');
      require(boxes.length===2,'bound count');
      for(const [i,box] of boxes.entries()){
        bounds++;
        const b=a.bounds[i];
        const head=box.querySelector('.row h3').textContent.toLowerCase();
        require(head.includes(b.cost),'cost label',head);
        const visible=box.querySelector('.row strong').textContent;
        require(visible===b.net,'100-sale amount',visible);
        const short=100-a.closed;
        require(box.textContent.includes(b.count?b.count+' sales with hindsight':short+(short===1?' sale short':' sales short')),'floor caption',box.textContent);
        const max=box.querySelector('p strong')?.textContent;
        require(max===String(b.max),'maximum count',max);
        const track=box.querySelector('.stripe').getBoundingClientRect(),
          line=box.querySelector('.stripe b').getBoundingClientRect(),amount=box.querySelector('.stripe i').getBoundingClientRect();
        const scale=track.width/Math.max(a.closed,100);
        require(Math.abs(amount.width-b.max*scale)<0.1,'bar length',amount.width);
        require(Math.min(Math.abs(line.left-track.left-100*scale),Math.abs(line.left+line.width/2-track.left-100*scale))<0.1,'100 mark',line.left);
        if(b.max>0)smallest=Math.min(smallest,amount.width);
        if(b.max&&amount.width<1)tiny.push([label,i,amount.width]);
      }
    }
    const clipped=[];
    for(const el of many('.choices a,#filters h2,#filters h3,#filters dd,#filters dt,#filters button,#filters p,#filters select,#filters .row,#filters .label,#filters strong,#filterGroup')){
      if(!el.clientWidth)continue;
      const box=el.getBoundingClientRect();
      if(el.scrollWidth>el.clientWidth+1||box.left < -0.5||box.right>width+0.5)clipped.push([el.tagName,el.className,el.clientWidth,el.scrollWidth]);
    }
    const canvas=document.createElement('canvas').getContext('2d'), style=getComputedStyle(f);
    canvas.font=style.font;
    const selectNeed=canvas.measureText(f.selectedOptions[0].textContent).width+padded(style.paddingLeft)+padded(style.paddingRight)+20;
    if(selectNeed>f.clientWidth+1)clipped.push(['selected text',selectNeed,f.clientWidth]);
    if(document.documentElement.scrollWidth>width)clipped.push('page');
    if(clipped.length)overflow++;
    require(!clipped.length,'clipping',clipped);
    map[label]=status();
  }
  if(edges){
    const names=Object.keys(expected);
    const graph=names.map(x=>names.flatMap((y,i)=>x.split('|').filter((s,n)=>y.split('|')[n]!==s).length===1?[i]:[]));
    const todo=[names.indexOf(key())],trail=[];
    while(todo.length){
      const options=graph[todo[todo.length-1]];
      if(options.length)todo.push(options.pop());else trail.push(todo.pop());
    }
    for(const index of trail.reverse().slice(1)){
      const label=names[index];
      goto(label);changes++;
      if(key()!==label||status()!==map[label])faults.push({label,msg:'transition mismatch'});
    }
  }
  return {width,states:n,cardCount,bounds,unavailable,empty,smallest,tiny,overflow,changes,faults,
          exclusions:edges?exclusions:undefined};
}
async function run(browser){
  const ctx=await browser.newContext({offline:true,serviceWorkers:'block',locale:'en-US',timezoneId:'Pacific/Auckland',
     viewport:{width:390,height:844},hasTouch:true,reducedMotion:'reduce'});
  await ctx.route('**/*',route=>{
    if(route.request().method()==='GET'&&route.request().url().split('#')[0]===url){result.requests++;return route.continue();}
    result.unexpected++;return route.abort();
  });
  const page=await ctx.newPage();
  page.setDefaultTimeout(5000);
  page.on('pageerror',()=>result.consoleErrors++);
  page.on('console',msg=>{if(msg.type()==='error')result.consoleErrors++});
  await page.goto(url+'#filters');
  await page.evaluate(()=>document.fonts.ready);
  const active=()=>page.evaluate(()=>[document.querySelector('.pane:not([hidden])')?.id,document.querySelector('.choices a[aria-current]')?.hash]);
  check((await active()).join()==='filters,#filters','direct fragment');
  const details=await page.locator('#filters details .explain').textContent();
  result.method=details.replace(/\s+/g,' ').trim();
  if(details.includes('A red number already includes'))result.copy.push('Price changes before charges may be red.');
  if(details.includes('change in gross proceeds'))result.copy.push('Price difference measures gains before charges, after deducting principal.');
  if(details.includes('uses the same 62¢ purchases'))result.copy.push('Distinguish resized Turnover baseline from displayed 62-cent calculations.');
  if(!/overlap|repeat(ed)? exposure|same (trades|observations)|share trades and dates/i.test(details))result.copy.push('Clarify overlapping histories.');
  const links=await page.locator('#filters .refs a').evaluateAll(nodes=>nodes.map(a=>a.getAttribute('href')));
  for(const item of links){
    const dest=new URL(item,url), present=dest.protocol==='file:'&&fs.existsSync(fileURLToPath(dest));
    check(present,'link '+item);result.links.push({item,present});
  }
  check(links.length>=5,'source coverage');
  const selected=()=>page.evaluate(()=>[document.querySelector('#filterGroup [aria-pressed=true]').dataset.v,
     document.querySelector('#filterRule').value,document.querySelector('#filterTime [aria-pressed=true]').dataset.v].join('|'));
  check(await selected()==='majors|10|later','default Broad Long hold');
  const shot=async label=>{
    if(!full)return;
    const target='Panel-'+id+'-full-'+label+'.png';
    const bytes=await page.screenshot({fullPage:true,animations:'disabled'});
    if(!fs.existsSync(local(target)))fs.writeFileSync(local(target),bytes,{flag:'wx'});
    result.screens.push({name:target,sha256:hash(local(target))});
  };
  await shot('default-390');
  const key=async (press,want,where)=>{
    await page.keyboard.press(press);
    const actual=await selected();check(actual===want,'keyboard '+where);
    result.interactions.push({press,want,actual});
  };
  await page.locator('.choices a[href="#filters"]').focus();
  for(const name of ['filterTime','filterTime','filterRule','filterGroup','filterGroup']){
     await page.keyboard.press('Tab');
     const current=await page.evaluate(()=>document.activeElement.closest('[id]')?.id);
     check(current===name,'keyboard Tab '+name);
  }
  await key('Space','solana|10|later','basket');
  await page.keyboard.press('Shift+Tab');await page.keyboard.press('Shift+Tab');
  await key('Home','solana|1|later','select first');
  await key('End','solana|12|later','select last idle');
  await key('ArrowUp','solana|11|later','previous missing');
  await page.locator('#filterTime [data-v=validation]').tap();
  check(await selected()==='solana|11|validation','touch period');
  await page.locator('#filterRule').selectOption('8');
  check(await selected()==='solana|8|validation','touch canceled');
  await page.locator('#filters summary').tap();
  check(await page.locator('#filters details').evaluate(el=>el.open),'open comparison notes');
  await page.locator('#filters summary').tap();
  await page.locator('.choices a[href="#pools"]').tap();
  await page.goBack();
  check((await active()).join()==='filters,#filters'&&await selected()==='solana|8|validation','back retained filter');
  await page.locator('#filterGroup [data-v=majors]').tap();
  check(await selected()==='majors|8|validation','touch basket');
  const widths=full?[320,360,367,368,390,445,446,480,680,681,768,800,801,880,980,981,1024,1200,1440]:[320,390,768,1440];
  for(const width of widths){
    await page.setViewportSize({width,height:width<=480?820:960});
    const record=await page.evaluate(matrix,{expected,edges:width===390||width===1440});
    check(!record.faults.length,'matrix '+width);
    check(record.states===48&&record.bounds===82&&record.unavailable===7&&record.cardCount===85&&record.empty===3,'counts '+width);
    if(record.changes){check(record.changes===624,'edges '+width);result.directedChanges.push(record.changes);}
    result.matrices.push(record);
    if(full&&[320,768,1440].includes(width)){
      await page.locator('#filterGroup [data-v=majors]').click();
      await page.locator('#filterTime [data-v=later]').click();
      await page.locator('#filterRule').selectOption('1');
      await page.evaluate(()=>scrollTo(0,0));
      await shot('turnover-'+width);
    }
  }
  await page.emulateMedia({forcedColors:'active'});
  await page.locator('.choices a[href="#filters"]').focus();
  for(let i=0;i<6;i++){
    await page.keyboard.press('Tab');
    const item=await page.evaluate(()=>{
      const el=document.activeElement, css=getComputedStyle(el);
      return {tag:el.tagName,selected:el.getAttribute('aria-pressed'),outline:css.outlineStyle,
        size:css.outlineWidth,visible:el.matches(':focus-visible'),offset:css.outlineOffset};
    });
    check(item.visible&&item.outline!=='none'&&parseFloat(item.size)>=1,'forced focus '+i);
    result.forced.push(item);
  }
  await ctx.close();
}
withBrowser(async browser=>{
  result.browser=browser.version();
  await run(browser);
  check(result.consoleErrors===0&&result.unexpected===0,'unexpected browser activity');
  const fileOut=local(title+'.json');
  const payload=JSON.stringify(result,null,2)+'\n';
  if(fs.existsSync(fileOut)){
    if(read(fileOut).toString('utf8')!==payload)throw Error('Receipt differs. Retain previous and use a new revision.');
  }else fs.writeFileSync(fileOut,payload,{flag:'wx'});
  console.log(JSON.stringify({digest:result.stage,receipt:hash(fileOut),widths:result.matrices.length,
    failures:result.failures,copy:result.copy,errors:result.matrices.flatMap(r=>r.faults).slice(0,5)}));
  if(result.failures.length||result.copy.length)process.exitCode=1;
}).catch(e=>{console.error(e.message.slice(0,380));process.exitCode=2;});
