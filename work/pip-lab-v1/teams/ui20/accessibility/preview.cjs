'use strict';
// Only the operator's self-contained report HTML or the bundled synthetic fixture.
const fs = require('node:fs');
const path = require('node:path');
const {createHash} = require('node:crypto');
const assert = require('node:assert/strict');
const {withBrowser} = require('../../../../pip-next-lab/lab.cjs');
const hash = data => createHash('sha256').update(data).digest('hex');
const profiles = [
  {id:'desktop', width:1280, height:800},
  {id:'touch', width:390, height:844, touch:true},
  {id:'narrow', width:320, height:720},
  {id:'forced', width:390, height:844, forced:true}
];
const defaults = {
  controls:'button[data-case]', chart:'svg[role="img"]', caption:'figcaption', 
  text:'button[data-case],figcaption,h1,p',
  names:['Vibe','Breezy','Jev','BeeBots']
};
const stamp = () => new Date().toISOString();
const compact = s => s.replace(/\s+/g,' ').trim();

// Sample the rendered backdrop at 3 points per line, hiding glyphs only.
// A text shadow, blend mode, unusual fill, photograph or gradient needs manual review.
async function contrast(page, selector) {
  const lines = await page.evaluate(sel=>{
    const seen=new Set(), lines=[];
    for(const block of document.querySelectorAll(sel)){
      const walker=document.createTreeWalker(block,NodeFilter.SHOW_TEXT);
      for(let t=walker.nextNode();t;t=walker.nextNode()){
        if(!t.textContent.trim()||seen.has(t)) continue;
        seen.add(t);
        const el=t.parentElement;
        if(!el.checkVisibility({opacityProperty:true,visibilityProperty:true})) continue;
        const s=getComputedStyle(el);
        let opacity=1;
        for(let ancestor=el;ancestor;ancestor=ancestor.parentElement)
          opacity*=Number(getComputedStyle(ancestor).opacity);
        const range=new Range(); range.selectNodeContents(t);
        const cssColor=el instanceof SVGElement ? s.fill : s.webkitTextFillColor;
        const color=/^rgba?\(/.test(cssColor)?cssColor.match(/[\d.]+/g).map(Number):null;
        const size=parseFloat(s.fontSize), bold=Number(s.fontWeight)>=700;
        for(const r of range.getClientRects()){
          if(r.width<2 || r.height<2)continue;
          lines.push({
            x:r.left+scrollX,y:r.top+scrollY,w:r.width,h:r.height,opacity,color,
            tag:el.localName,ref:t.textContent.trim().slice(0,44),
            min:size>=24||(size>=56/3&&bold)?3:4.5
          });
        }
      }
    }
    return lines;
  },selector);
  const shot = await page.screenshot({fullPage:true,scale:'css',animations:'disabled',
    style:'*{-webkit-text-fill-color:transparent!important;text-shadow:none!important}svg text,svg tspan{opacity:0!important}'});
  return await page.evaluate(async ({lines,encoded})=>{
    const bytes=Uint8Array.from(atob(encoded),s=>s.charCodeAt(0));
    const img=await createImageBitmap(new Blob([bytes],{type:'image/png'}));
    const c=document.createElement('canvas'); c.width=img.width;c.height=img.height;
    const ctx=c.getContext('2d',{willReadFrequently:true});ctx.drawImage(img,0,0);
    const linear=v=>v<=0.04045?v/12.92:Math.pow((v+.055)/1.055,2.4);
    const luma=arr=>[.2126,.7152,.0722].reduce((sum,k,i)=>sum+k*linear(arr[i]/255),0);
    let minimum=Infinity, skipped=0, sampled=0, worst=null;
    const low=[];
    for (const line of lines){
      if(!line.color){skipped++;continue}
      const y=Math.floor(line.y+line.h*.5);
      const tests=[];
      for(const f of [.2,.5,.8]){
        const x=Math.floor(line.x+f*line.w);
        if(x<0||x>=img.width||y<0||y>=img.height)continue;
        const bg=Array.from(ctx.getImageData(x,y,1,1).data).slice(0,3);
        const a=(line.color[3]??1)*line.opacity;
        const fg=bg.map((v,i)=>line.color[i]*a+v*(1-a));
        const x1=luma(bg),x2=luma(fg);
        tests.push((Math.max(x1,x2)+.05)/(Math.min(x1,x2)+.05));
      }
      if(!tests.length){skipped++;continue}
      sampled++;
      const ratio=Math.min(...tests);
      const row={element:line.tag,sample:line.ref,ratio:+ratio.toFixed(3),minimum:line.min};
      if(ratio<minimum){minimum=ratio;worst=row}
      if(ratio<line.min)low.push(row);
    }
    img.close();
    return {sampled,skipped,worst,low:low.slice(0,6),lowCount:low.length};
  },{lines,encoded:shot.toString('base64')});
}

async function keyboardTo(page, selector, index) {
  const seen=new Set();
  for(let step=0;step<60;step++){
    const status = await page.evaluate(({selector,index})=>{
      const controls=Array.from(document.querySelectorAll(selector));
      const a=document.activeElement;
      return {ok:a===controls[index],id:Array.from(document.querySelectorAll('*')).indexOf(a),
        inGroup:controls.includes(a),isTab:a?.getAttribute('role')==='tab'};
    },{selector,index});
    if(status.ok)return true;
    if(seen.has(status.id))return false;
    seen.add(status.id);
    await page.keyboard.press(status.isTab&&status.inGroup?'ArrowRight':'Tab');
  }
  return false;
}

async function audit(browser, html, cfg, profile){
  const {width,height,touch=false,forced=false}=profile;
  const ctx=await browser.newContext({viewport:{width,height},isMobile:touch,hasTouch:touch,
    colorScheme:'dark',reducedMotion:'reduce',forcedColors:forced?'active':'none',
    deviceScaleFactor:1,locale:'en-US',offline:true,serviceWorkers:'block',acceptDownloads:false});
  const page=await ctx.newPage();
  const result={profile:profile.id,viewport:[width,height],blocked:0,errors:0,failures:[],review:[],states:[]};
  const issue=(name,target='failures')=>{if(!result[target].includes(name))result[target].push(name)};
  const local='https://study.invalid/report.html';
  let served=false;
  await ctx.route('**/*',route=>{
    const req=route.request();
    if(req.url()===local&&req.isNavigationRequest()&&!served){
      served=true;
      return route.fulfill({status:200,contentType:'text/html; charset=utf-8',body:html});
    }
    result.blocked++;
    return route.abort('blockedbyclient');
  });
  await ctx.routeWebSocket('**/*',async route=>{result.blocked++; await route.close()});
  page.on('pageerror',()=>result.errors++);
  page.on('console',m=>{if(m.type()==='error')result.errors++});
  page.setDefaultTimeout(2500);
  try {
    await page.goto(local,{waitUntil:'load'});
    await page.evaluate(()=>document.fonts.ready);
    const controls=page.locator(cfg.controls);
    result.count=await controls.count();
    result.browserWidth=await page.evaluate(()=>innerWidth);
    if(result.browserWidth>width+1)issue('mobile-viewport');
    if(result.count!==4){issue('case-count');return result}
    const start=await controls.evaluateAll(nodes=>nodes.map(el=>{
      const s=getComputedStyle(el);
      return {outline:s.outline,offset:s.outlineOffset,shadow:s.boxShadow};
    }));
    result.controls=[];
    for(let i=0;i<4;i++){
      const button=controls.nth(i);
      const ax=compact(await button.ariaSnapshot());
      const box=await button.boundingBox();
      const size=box?[Math.floor(box.width),Math.floor(box.height)]:[0,0];
      result.controls.push({name:ax.slice(0,100),size});
      if(!/^- (button|tab|radio|link) ".+?"/.test(ax))issue('case-name');
      if(Math.min(...size)<24)issue('small-target');
      if(touch&&Math.min(...size)<44)issue('under-44-touch','review');
    }
    const captions=new Set(), chartNames=new Set();
    let firstCaption='';
    for(const i of [0,1,2,3,0]){
      const button=controls.nth(i);
      const state={index:i};
      if(touch) {
        try{await button.tap()}catch{issue('touch-activation');continue}
      } else {
        state.reached=await keyboardTo(page,cfg.controls,i);
        if(!state.reached){issue('keyboard-unreachable');continue}
        state.focus=await button.evaluate((el,before)=>{
          const s=getComputedStyle(el);
          const rect=el.getBoundingClientRect();
          const hit=document.elementFromPoint(rect.left+rect.width/2,rect.top+rect.height/2);
          return {ring:(s.outlineStyle!=='none'&&parseFloat(s.outlineWidth)>0&&(s.outline!==before.outline||s.outlineOffset!==before.offset))||
            (s.boxShadow!=='none'&&s.boxShadow!==before.shadow),
            exposed:!!hit&&el.contains(hit),visible:el.matches(':focus-visible')};
        },start[i]);
        if(!state.focus.ring)issue('focus-ring','review');
        if(!state.focus.exposed)issue('obscured-control');
        await page.keyboard.press('Enter');
      }
      await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
      // Let Chromium finish fading its transient native tap overlay before sampling color.
      if(touch)await page.evaluate(()=>new Promise(resolve=>{let n=21;function tick(){if(n--<=0)resolve();else requestAnimationFrame(tick)}tick()}));
      const metrics=await page.evaluate(cfg=>{
        const buttons=Array.from(document.querySelectorAll(cfg.controls));
        const current=buttons.map(el=>el.matches('[aria-pressed=true],[aria-selected=true],[aria-checked=true],[aria-current=true],[aria-current=page],:checked'));
        const clipped=buttons.some(el=>el.scrollWidth>el.clientWidth+1||el.scrollHeight>el.clientHeight+1);
        const cap=document.querySelector(cfg.caption);
        const announced=document.querySelector('#announce[aria-live=polite]');
        const linked=buttons.some(el=>el.getAttribute('role')==='tab'&&el.getAttribute('aria-controls')&&
          document.getElementById(el.getAttribute('aria-controls'))?.contains(cap));
        return {current,clipped,announcement:announced?.textContent||'inspect',
          overflow:Math.max(0,document.documentElement.scrollWidth-document.documentElement.clientWidth),
          caption:cap?.innerText?.trim()||'',visible:!!cap?.checkVisibility({opacityProperty:true,visibilityProperty:true})};
      },cfg);
      state.overflow=metrics.overflow;
      state.announcement=metrics.announcement;
      state.selected=metrics.current.flatMap((v,index)=>v?[index]:[]);
      if(state.overflow>1)issue('horizontal-overflow');
      if(metrics.clipped)issue('control-clipped');
      if(state.selected.length!==1||state.selected[0]!==i)issue('selection-state');
      if(metrics.announcement==='inspect')issue('announcement','review');
      if(!metrics.visible||!metrics.caption)issue('caption-missing');
      const cap=compact(metrics.caption);
      state.caption=cap.slice(0,120);
      if(!result.states.length)firstCaption=cap;
      else if(i===0&&cap!==firstCaption)issue('return-caption');
      if(cfg.names?.[i]&&!new RegExp(cfg.names[i],'i').test(cap))issue('caption-mismatch');
      captions.add(cap);
      const chart=page.locator(cfg.chart).filter({visible:true}).first();
      const chartName=await chart.count()?compact(await chart.ariaSnapshot()):'';
      state.chart=chartName.slice(0,116);
      chartNames.add(chartName);
      if(!/^- (slider|img|graphics-document|figure|group|table) ".+?"/.test(chartName))issue('chart-name');
      if(!forced&&result.states.length<4){
        state.text=await contrast(page,cfg.text);
        if(state.text.lowCount)issue('contrast');
        if(state.text.skipped||!state.text.sampled)issue('unsampled-text','review');
      }
      result.states.push(state);
    }
    if(captions.size!==4)issue('stale-caption');
    if(chartNames.size!==4)issue('static-chart-name','review');
    if(result.states.length!==5)issue('incomplete-switches');
    if(result.blocked>0)issue('unexpected-request');
    if(result.errors>0)issue('browser-errors');
    return result;
  } finally {await ctx.close()}
}

async function run(browser,html,config,kind) {
  const report={kind,createdUTC:stamp(),browser:browser.version(),sha256:hash(html),config,profiles:[]};
  for (const p of profiles) report.profiles.push(await audit(browser,html,config,p));
  report.failures=[...new Set(report.profiles.flatMap(p=>p.failures))];
  report.review=[...new Set(report.profiles.flatMap(p=>p.review))];
  return report;
}
function save(name,data) {
  if(!/^[A-Za-z0-9_-]+$/.test(name))throw Error('Use a short local receipt name');
  const file=path.join(__dirname,name+'.json');
  fs.writeFileSync(file,JSON.stringify(data,null,2)+'\n',{encoding:'utf8',flag:'wx'});
}
function mutate(source) {
  return source
    .replace('</style>','main {min-width:520px} button {font-size:10px; min-height:0; height:20px; padding:0} button:focus-visible {outline:none} figcaption {color:#27303b}</style>')
    .replace("String(i===j)","'false'")
    .replace("caption.textContent=controls[i]","caption.textContent=controls[0]")
    .replace("chart.setAttribute('aria-label',controls[i].textContent+' sample chart');","chart.removeAttribute('aria-label');");
}
withBrowser(async browser=>{
  const [method,input,output,conf]=process.argv.slice(2);
  if(method==='isolate'){
    const clean=fs.readFileSync(path.join(__dirname,'control.html'),'utf8');
    const faults=[
      ['horizontal-overflow', '</style>', 'main{min-width:520px}</style>'],
      ['small-target', '</style>', 'button{font-size:10px;min-height:0;height:20px;padding:0}</style>'],
      ['contrast', '</style>', 'figcaption{color:#27303b}</style>'],
      ['focus-ring', '</style>', 'button:focus-visible{outline:none}</style>'],
      ['stale-caption', 'caption.textContent=controls[i]', 'caption.textContent=controls[0]'],
      ['chart-name', "chart.setAttribute('aria-label',controls[i].textContent+' sample chart');", ''],
      ['selection-state', 'String(i===j)', "'false'"],
      ['keyboard-unreachable', 'data-case="three"', 'data-case="three" tabindex="-1"'],
      ['announcement','role="status"','']
    ];
    const receipt={kind:'Isolated synthetic faults at 320 CSS pixels',createdUTC:stamp(),
      browser:browser.version(),checker:hash(fs.readFileSync(__filename)),control:hash(clean),rows:[]};
    const reference=await audit(browser,clean,defaults,profiles[2]);
    assert.deepEqual([reference.failures,reference.review],[[],[]]);
    for(const [expected,from,to] of faults){
      const html=clean.replace(from,to);
      assert.notEqual(html,clean);
      const row=await audit(browser,html,defaults,profiles[2]);
      receipt.rows.push({expected,sha256:hash(html),detected:[...row.failures,...row.review].includes(expected),
        failures:row.failures,review:row.review,blocked:row.blocked,errors:row.errors});
    }
    receipt.missed=receipt.rows.filter(r=>!r.detected).map(r=>r.expected);
    console.log(JSON.stringify({isolated:receipt.rows.length,missed:receipt.missed}));
    if(input)save(input,receipt);
    assert.deepEqual(receipt.missed,[]);
    return;
  }
  if(method==='self-test'){
    const html=fs.readFileSync(path.join(__dirname,'control.html'),'utf8');
    const clean=await run(browser,html,defaults,'Synthetic control');
    const broken=await run(browser,mutate(html),defaults,'Synthetic faults');
    const found=[...broken.failures,...broken.review];
    const expected=['horizontal-overflow','small-target','contrast','focus-ring','stale-caption','chart-name','selection-state'];
    const summary={cleanFailures:clean.failures,cleanReview:clean.review,detected:found,
      missed:expected.filter(key=>!found.includes(key)),expected};
    console.log(JSON.stringify(summary));
    if(input)save(input,{summary,clean,broken});
    assert.deepEqual([clean.failures,clean.review,summary.missed],[[],[],[]]);
    return;
  }
  if(method!=='report'||!input||!output)throw Error('Use self-test [receipt] or report input.html receipt [config.json]');
  const cfg=conf?{...defaults,...JSON.parse(fs.readFileSync(conf,'utf8'))}:defaults;
  const html=fs.readFileSync(input,'utf8');
  const report=await run(browser,html,cfg,'Local offline report');
  save(output,report);
  console.log(JSON.stringify({failures:report.failures,review:report.review,sha256:report.sha256}));
  if(report.failures.length)process.exitCode=1;
}).catch(e=>{console.error(e.stack?.slice(0,640)||e.message);process.exitCode=1});

