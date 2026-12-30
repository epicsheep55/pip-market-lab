// Reconstruct the 4 x 4 panel from local CSVs and verify user-driven transitions.
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {createHash} = require('node:crypto');
const assert = require('node:assert/strict');
const {withBrowser}=require('../../../../pip-next-lab/lab.cjs');
const lab=path.resolve(__dirname,'../../..'), id=process.argv[2]||'226b69d65b15';
assert.match(id,/^[0-9a-f]{12}$/);
const report=path.join(lab,'results_room','View-'+id+'.html');
const uri=pathToFileURL(report).href;
const digest=file=>createHash('sha256').update(fs.readFileSync(file)).digest('hex');
const evidence={preview:digest(report),checker:digest(__filename),sources:{},screens:[]};
assert.equal(evidence.preview.slice(0,12),id);
function csv(name){
  const file=path.join(lab,'teams',name);
  evidence.sources[name]=digest(file);
  const [header,...lines]=fs.readFileSync(file,'utf8').replace(/^\uFEFF/,'').trim().split(/\r?\n/);
  const keys=header.split(',');
  return lines.map(line=>{
    assert.ok(!line.includes('"'));
    const parts=line.split(',');
    assert.equal(parts.length,keys.length);
    return Object.fromEntries(keys.map((k,i)=>[k,parts[i]]));
  });
}
const series=['total','breezy','bizzy','boozy'];
const rules=['fixed_1','fixed_2','fixed_5','trail_1'];
const route=[0,1,2,0,3,1,3,2,1,0,2,3,0];
const peaks=Object.fromEntries(csv('bee_peaks/Peaks.csv').map(r=>[r.series,r]));
const snapshots=Object.fromEntries(csv('bee_peaks/Snapshots.csv').map(r=>[r.series,r]));
const raw=csv('beebots/beebots-30-days-hourly.csv');
const exits=csv('execution20/bee_exit/Decisions.csv').filter(r=>r.evidence==='continuous');
const readCents=s=>Math.round(Number(s.replace(/[+$,]/g,'').replace('−','-'))*100);
const parseStamp=s=>Date.parse(s.replace('Sept','Sep').replace(',','').replace(' UTC',' GMT'));
const expectedTime=(s,stamp)=>assert.equal(parseStamp(s),Date.parse(stamp),s+' != '+stamp);
assert.equal(exits.length,16);
assert.equal(raw.length,632);
const indexed=Object.fromEntries(raw.map(r=>[r.hour_utc,r]));
const independent = {};
for(const account of series){
  const amount=row=>readCents(row[account+'_usd']);
  const base=account==='total'?99900:33300;
  const high=raw.reduce((max,r)=>amount(r)>amount(max)?r:max,raw[0]);
  assert.equal(high.hour_utc,peaks[account].peak_utc);
  assert.equal(+peaks[account].above,raw.filter(row=>amount(row)>base).length);
  assert.equal(+peaks[account].last,amount(raw.at(-1)));
  assert.equal(high.hour_utc,snapshots[account].hour_utc);
  for(const col of series)assert.equal(readCents(high[col+'_usd']),+snapshots[account][col]);
  for(const rule of rules){
    const item=exits.find(row=>row.account===account&&row.rule===rule);
    let highWater=base, found=false;
    for(let i=0;i<raw.length-1;i++){
      const row=raw[i],next=raw[i+1],price=amount(row);
      highWater=Math.max(highWater,price);
      const signal=rule==='trail_1'?
        highWater*100>=base*101&&price*100<=highWater*99:
        price*100>=base*(100+Number(rule.slice(-1)));
      if(signal){
        assert.equal(Date.parse(next.hour_utc)-Date.parse(row.hour_utc),3600000);
        assert.equal(item.trigger_utc,row.hour_utc);
        assert.equal(item.needed_next_utc,next.hour_utc);
        assert.equal(readCents(item.trigger_usd),price);
        assert.equal(readCents(item.reading_or_continued_usd),amount(next));
        assert.equal(readCents(item.change_before_ai),amount(next)-base);
        if(account==='total') assert.equal(readCents(item.change_full_ai),amount(next)-base-4235);
        found=true;break;
      }
      if(Date.parse(next.hour_utc)-Date.parse(row.hour_utc)>3600000){
        assert.equal(item.status,'history_gap');
        assert.equal(Date.parse(item.stopped_at_first_gap_utc),Date.parse(row.hour_utc)+3600000);
        found=true;break;
      }
    }
    assert.ok(found);
    independent[account+'/'+rule]=item;
  }
}
evidence.continuousChoices=Object.values(independent).map(v=>[v.account,v.rule,v.status,v.trigger_utc,v.needed_next_utc,v.change_before_ai]);

async function read(page){
  return page.evaluate(()=>{
    const $=s=>document.querySelector(s), all=(root,s)=>Array.from(root.querySelectorAll(s));
    const text=id=>$('#'+id).innerText.trim();
    const pick=el=>[el.querySelector('strong').innerText.trim(),el.querySelector('small').innerText.trim()];
    return {case:$('#summary').dataset.study,period:$('#summary').dataset.period,choice:$('#view').value,
      selected:all(document,'[data-peak][aria-pressed=true]').map(el=>el.dataset.peak),
      rule:all(document,'[data-rule][aria-pressed=true]').map(el=>el.dataset.rule),
      top:text('topHour'),subject:text('exitSubject'),mark:$('#chart [data-high]').dataset.high,
      announcement:text('announce'),headline:text('end'),detail:text('readout'),
      rows:Object.fromEntries(all($('#beeRows'),'button').map(el=>[el.dataset.peak,all(el,':scope > span').map(pick)])),
      exit:all($('#exitResult'),':scope > div').map(pick),verdict:text('exitVerdict'),
      focus:document.activeElement.dataset.peak||document.activeElement.dataset.rule||document.activeElement.id,
      minHeight:Math.min(...all(document,'[data-peak],[data-rule]').map(el=>el.getBoundingClientRect().height)),
      overflow:document.documentElement.scrollWidth-innerWidth};
  });
}

function verify(d,key,rule,focus){
  assert.equal(d.case,'bees');assert.equal(d.period,key);assert.equal(d.choice,key);
  assert.deepEqual(d.selected,[key]);assert.deepEqual(d.rule,[rule]);
  if(focus)assert.equal(d.focus,focus);
  assert.ok(d.minHeight>=24);assert.equal(d.overflow,0);
  assert.equal(+d.mark*1000,Date.parse(peaks[key].peak_utc));
  expectedTime(d.top.slice(d.top.search(/\d{1,2} [A-Za-z]+ 2026/)),peaks[key].peak_utc);
  assert.equal(readCents(d.headline),+peaks[key].last);
  assert.ok(d.subject.toLowerCase().includes(key==='total'?'combined':key));
  assert.ok(d.announcement.toLowerCase().includes(d.top.toLowerCase()));
  for(const id of series){
    const [label,now,peak,end,above]=d.rows[id];
    assert.equal(label[0].toLowerCase(),id==='total'?'all three':id);
    assert.equal(readCents(now[0]),+snapshots[key][id]);
    assert.equal(readCents(now[1]),+snapshots[key][id+'_gain']);
    assert.equal(readCents(peak[0]),+peaks[id].peak);
    assert.equal(readCents(end[0]),+peaks[id].last);
    assert.equal(readCents(end[1]),+peaks[id].final_change);
    assert.equal(above[0],peaks[id].above+' / 632');
  }
  const item=independent[key+'/'+rule];
  if(item.status==='history_gap'){
    assert.deepEqual(d.exit.map(a=>a[0]),['Data gap','Unknown','Unknown']);
    expectedTime(d.exit[0][1],item.stopped_at_first_gap_utc);
  }else{
    assert.deepEqual(d.exit.map(a=>readCents(a[0])),[item.trigger_usd,item.reading_or_continued_usd,item.change_before_ai].map(readCents));
    expectedTime(d.exit[0][1],item.trigger_utc);
    expectedTime(d.exit[1][1],item.needed_next_utc);
    if(key==='total'){
      const values=d.verdict.match(/[+−]?\$[\d,]+\.\d{2}/g).map(readCents);
      assert.deepEqual(values,[4235,readCents(item.reading_or_continued_usd)-4235,readCents(item.change_full_ai)]);
    }else assert.ok(/unknown/i.test(d.verdict));
  }
}

async function inspect(browser,width,touch){
  const ctx=await browser.newContext({viewport:{width,height:840},hasTouch:touch,offline:true,serviceWorkers:'block',
    colorScheme:'dark',locale:'en-US',timezoneId:'Asia/Jerusalem',reducedMotion:'reduce'});
  const errors=[];
  try{
    await ctx.route('**/*',route=>{
      if(route.request().method()==='GET'&&route.request().url().split('#')[0]===uri)return route.continue();
      errors.push('unexpected resource');return route.abort();
    });
    const page=await ctx.newPage();
    page.on('pageerror',e=>errors.push(e.message.slice(0,120)));
    page.setDefaultTimeout(6000);
    await page.goto(uri+'#bees');await page.waitForSelector('html[data-ready=yes]');
    const first=await read(page);
    verify(first,'total','fixed_1');
    const states={},changes=[];
    for(const [i,num] of route.entries()){
      const key=series[num];
      const act=async selector=>{
        const target=page.locator(selector);
        if(touch)await target.tap();
        else await target.press('Space');
      };
      if(i){
        await act('[data-peak='+key+']');
        const after=await read(page);
        verify(after,key,'trail_1',touch?null:key);
        changes.push(series[route[i-1]]+' → '+key);
      }
      for(const rule of rules){
        await act('[data-rule='+rule+']');
        const data=await read(page);
        verify(data,key,rule,touch?null:rule);
        const saved={top:data.top,headline:data.headline,rows:data.rows,exit:data.exit,verdict:data.verdict};
        const index=key+'/'+rule;
        if(states[index])assert.deepEqual(saved,states[index]);else states[index]=saved;
      }
    }
    assert.equal(new Set(changes).size,12);
    assert.equal(Object.keys(states).length,16);
    await page.locator('#cases [data-case=jev]').press('Enter');
    assert.equal(await page.locator('#peakBoard').isVisible(),false);
    assert.equal(await page.locator('#exitExperiment').isVisible(),false);
    assert.deepEqual(errors,[]);
    evidence.screens.push({width,touch,direct:'#bees',changes,controlActivations:route.length*4,states,errors});
    console.log(width,touch?'touch':'keyboard','16 combinations, 12 ordered changes and 52 rule activations matched.');
  } finally {await ctx.close();}
}
withBrowser(async browser=>{
  await inspect(browser,320,true);
  await inspect(browser,1366,false);
  const dest=path.join(__dirname,'Bees-'+id+'.json'),body=JSON.stringify(evidence,null,2)+'\n';
  if(fs.existsSync(dest))assert.ok(body===fs.readFileSync(dest,'utf8'),'Preserve first receipt');
  else fs.writeFileSync(dest,body,{flag:'wx'});
}).catch(error=>{console.error(error.stack.slice(0,850));process.exitCode=1});
