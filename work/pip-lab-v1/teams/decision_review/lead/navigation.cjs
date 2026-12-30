// Local-only browser test of the first two panels, actual history and single-setting changes.
const fs=require('node:fs'), path=require('node:path'), hash=require('node:crypto');
const {pathToFileURL,fileURLToPath}=require('node:url');
const {withBrowser}=require('../../../../pip-next-lab/lab.cjs');
const id=process.argv[2];
if (!/^[0-9a-f]{12}$/.test(id)) throw Error('Preview identifier');
const file=path.resolve(__dirname,'../../../decision_lab/Lab-'+id+'.html');
const read=p=>fs.readFileSync(p), sha=b=>hash.createHash('sha256').update(b).digest('hex');
const html=read(file),source=html.toString('utf8').replace(/\r\n?/g,'\n');
const url=pathToFileURL(file).href;
const records=JSON.parse(read(path.resolve(__dirname,'Records-'+id+'.json')));
if (records.preview_sha256!==sha(html)) throw Error('Record mismatch');
const script=source.match(/<script>([\s\S]+?)<\/script>/)[1];
const cspHash=hash.createHash('sha256').update(script).digest('base64');
const evidence={page:sha(html),reviewer:sha(read(__filename)),scope:'Panels 1 and 2 only',links:[],runs:[],
  cspMatches:source.includes("script-src 'sha256-"+cspHash+"'"),connectionBlock:source.includes("connect-src 'none'"),
  faults:[],unexpectedRequests:0,consoleErrors:0};
const add=(w,what,detail)=>evidence.faults.push({width:w,what,detail});
async function review(browser,width) {
  const context=await browser.newContext({offline:true,serviceWorkers:'block',locale:'en-US',
    timezoneId:width===390?'Pacific/Auckland':'America/Los_Angeles',
    viewport:{width,height:width===390?844:900},hasTouch:width===390,reducedMotion:'reduce'});
  await context.route('**/*',r=>{
    if (r.request().url().split('#')[0]===url&&r.request().method()==='GET') return r.continue();
    evidence.unexpectedRequests++; return r.abort();
  });
  const page=await context.newPage();
  page.setDefaultTimeout(5000);
  page.on('pageerror',()=>evidence.consoleErrors++);
  page.on('console',msg=>{if(msg.type()==='error')evidence.consoleErrors++});
  const run={width,nav:[],blocks:[]}; evidence.runs.push(run);
  const act=s=>width===390?page.locator(s).tap():page.locator(s).click();
  async function check(where,panel) {
    const nav=await page.evaluate(()=>({
      fragment:location.hash,shown:[...document.querySelectorAll('.pane:not([hidden])')].map(x=>x.id),
      active:[...document.querySelectorAll('.choices a[aria-current]')].map(a=>a.hash.slice(1)),
      overflow:document.documentElement.scrollWidth>innerWidth}));
    run.nav.push({where,expected:panel,...nav});
    if(nav.shown.join()!==panel||nav.active.join()!==panel||nav.overflow) add(width,'navigation',where);
  }
  await page.goto(url); await page.evaluate(()=>document.fonts.ready);
  await check('direct default','pools');
  if(!evidence.links.length){
    const links=await page.evaluate(()=>[...document.links].filter(a=>!a.closest('#rounds')&&a.hash!=='#rounds')
      .map(a=>({target:a.getAttribute('href'),self:a.getAttribute('href').startsWith('#'),
              fragmentOK:!a.getAttribute('href').startsWith('#')||!!document.getElementById(a.hash.slice(1))})));
    for(const rec of links){
      const t=new URL(rec.target,url);
      rec.local=t.protocol==='file:';
      rec.exists=rec.local&&fs.existsSync(fileURLToPath(t));
      if(!rec.local||!rec.exists||!rec.fragmentOK)add(width,'local link',rec.target);
      evidence.links.push(rec);
    }
  }
  await act('.choices a[href="#hold"]'); await check('open second panel','hold');
  await page.goBack(); await check('back to initial empty fragment','pools');
  await page.goForward(); await check('forward to hold','hold');
  await page.goto(url+'#pools'); await check('explicit pools','pools');
  await act('#costDetail summary');
  await page.locator('#price').focus();
  await page.keyboard.press('Home');
  for(let n=0;n<47;n++)await page.keyboard.press('ArrowRight');
  await act('#reserveMode [data-v="unchanged"]');
  const frozen=()=>page.evaluate(()=>[document.querySelector('#price').value,document.querySelector('#readout').value,
    document.querySelector('#reserveMode [aria-pressed=true]').dataset.v,document.querySelector('#ratioText').textContent,
    document.querySelector('#revGrid').textContent]);
  const initial=await frozen();
  if(initial[0]!=='47'||initial[1]!=='0.47%'||initial[2]!=='unchanged'||!initial[3].includes('6 of 6'))add(width,'47 bp status',initial.slice(0,4));
  for(const [panel,settings] of [['pools',['poolTime','setup','cut','exitRule']],['hold',['years','longCost','remove','bars']]]){
    if(panel==='hold')await act('.choices a[href="#hold"]');
    const block=await page.evaluate(({panel,settings,records})=>{
      const q=s=>document.querySelector(s), all=s=>Array.from(document.querySelectorAll(s));
      const get=id=>q('#'+id), txt=id=>get(id).textContent;
      const choices=settings.map(n=>all('#'+n+' button').map(b=>b.dataset.v));
      const start=settings.map(n=>q('#'+n+' [aria-pressed=true]').dataset.v);
      const states=choices.reduce((a,vals)=>a.flatMap(p=>vals.map(v=>[...p,v])),[[]]);
      const targets=states.map(v=>states.flatMap((t,i)=>t.filter((n,k)=>n!==v[k]).length===1?[i]:[]));
      const walk=[],stack=[states.findIndex(v=>v.join()===start.join())];
      while(stack.length){
        const t=targets[stack.at(-1)]; if(t.length)stack.push(t.pop());else walk.push(stack.pop());
      }
      walk.reverse();
      const errors=[],initial={},seen=new Set(),singular=new Set(),negativeWarnings=new Set();
      function dollars(n){ return n==null?'Unknown':'$'+(Math.floor((n+50)/100)/10000).toFixed(4); }
      for(const [offset,index] of walk.entries()){
        const combo=states[index],label=combo.join('|');
        const verify=(test,what)=>{if (!test)errors.push(what+' '+label)};
        const changed=offset?combo.findIndex((v,j)=>v!==states[walk[offset-1]][j]):-1;
        if(changed!==-1)q('#'+settings[changed]+' [data-v="'+combo[changed]+'"]').click();
        for(const [j,name] of settings.entries()){
          const on=all('#'+name+' [aria-pressed=true]');
          verify(on.length===1&&on[0].dataset.v===combo[j],'selection '+name);
        }
        const result=panel==='pools'?['gates','timing','lines','settlement'].map(txt).join('|'):
          ['bars','longDetail','basis','longInsight'].map(txt).join('|');
        if(seen.has(index))verify(initial[index]===result,'unstable transition');
        else initial[index]=result;
        seen.add(index);
        if(panel==='pools'){
          const p=records.paths.find(v=>[v.clock,v.setup,v.fee,v.rule].join('|')===label);
          verify(q('#settlement .big').textContent===dollars(p.terminal),'balance');
          verify(txt('gates').includes('0 of 3')&&txt('gates').includes('$8.00'),'admission');
          verify(offset?txt('announce').includes(dollars(p.terminal)):txt('announce')===q('#pools h2').textContent,'live message');
          if(p.wins===1&&!txt('settlement').includes('1 win in'))singular.add(label);
          if(p.negative_receipts.length&&!txt('settlement').includes('fee exceeded'))negativeWarnings.add(label);
        } else {
          const [window,cost,remove,mode]=combo;
          const a=records.long.find(v=>v.window===window&&v.mode===mode&&v.cost===cost);
          const amount=dollars(remove==='full'?a.final:8000000+a.without_best);
          verify(q('#longDetail .big').textContent===amount,'balance');
          verify(q('#bars [aria-pressed=true]').getAttribute('aria-label').includes(amount),'bar selection');
          verify(offset?txt('announce').includes(amount):txt('announce')===q('#hold h2').textContent,'live message');
        }
      }
      return {panel,states:seen.size,directedTransitions:walk.length-1,errors:[...new Set(errors)],
              singular:[...singular],missingFeeWarnings:[...negativeWarnings]};
    },{panel,settings,records});
    run.blocks.push(block);
    if(block.errors.length||block.singular.length||block.missingFeeWarnings.length)add(width,'state verification',panel);
    if(JSON.stringify(initial)!==JSON.stringify(await frozen()))add(width,'slider changed',panel);
  }
  await act('#years [data-v="early"]');await act('#remove [data-v="less"]');await act('#bars [data-v="Once"]');
  await act('.choices a[href="#pools"]');await check('return to explicit pools','pools');
  await page.goBack();await check('restore explicit hold','hold');
  run.longAfterBack=await page.locator('#longDetail .big').textContent();
  if(run.longAfterBack!=='$7.6961')add(width,'retained early Once',run.longAfterBack);
  await page.goForward();await check('restore explicit pools','pools');
  run.sliderRetained=JSON.stringify(initial)===JSON.stringify(await frozen());
  if(!run.sliderRetained)add(width,'slider after history','lost');
  await act('a[href="#sources"]'); await page.waitForFunction(()=>document.getElementById('sources').open);
  await check('sources retains visible experiment','pools');
  await page.goto(url+'#hold'); await page.reload();await check('cold link to hold','hold');
  await context.close();
}
withBrowser(async browser=>{
  for(const width of [390,1440])await review(browser,width);
  const output=path.resolve(__dirname,'Transitions-'+id+'.json');
  const data=JSON.stringify(evidence,null,2)+'\n';
  if(fs.existsSync(output)){
    if(fs.readFileSync(output,'utf8')!==data)throw Error('Retain prior evidence separately');
  }else fs.writeFileSync(output,data,{flag:'wx'});
  console.log(JSON.stringify({faults:evidence.faults,links:evidence.links.length,
    errors:evidence.consoleErrors,unexpectedRequests:evidence.unexpectedRequests}));
}).catch(e=>{console.error(e.message.slice(0,450));process.exitCode=1});
