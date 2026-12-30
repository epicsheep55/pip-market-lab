// Compare browser-visible peak and exit controls to the offline public series and two local reviews.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {pathToFileURL}=require('node:url');
const {withBrowser}=require('../../../../pip-next-lab/lab.cjs');
const preview=process.argv[2]||'View-226b69d65b15.html';
const hypothetical=process.argv[3]==='--snap';
if(!/^View-[a-f0-9]+\.html$/.test(preview)) throw Error('Use a local preview');
const file=path.join(__dirname,'../../../results_room',preview), url=pathToFileURL(file).href;
const hash=bytes=>crypto.createHash('sha256').update(bytes).digest('hex');
const result={preview,sha256:hash(fs.readFileSync(file)),inputs:{},results:[],errors:[],markerMisses:[]};
function csv(name){
  const data=fs.readFileSync(path.join(__dirname,'../..',name));
  result.inputs[name]=hash(data);
  const [head,...body]=data.toString().trim().split(/\r?\n/);
  if(body.some(line=>line.includes('"')))throw Error('Quoted input requires CSV reader');
  const fields=head.split(',');
  return body.map(line=>Object.fromEntries(line.split(',').map((v,i)=>[fields[i],v])));
}
const marks=csv('beebots/beebots-30-days-hourly.csv');
const peaks=csv('bee_peaks/Peaks.csv'),snapshots=csv('bee_peaks/Snapshots.csv');
const decisions=csv('execution20/bee_exit/Decisions.csv').filter(r=>r.evidence==='continuous');
const cases=['total','breezy','bizzy','boozy'], rules=['fixed_1','fixed_2','fixed_5','trail_1'];
const cents=usd=>Math.round(+usd*100);
const money=c=>(c<0?'−':'')+'$'+(Math.abs(c)/100).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
const signed=c=>(c>0?'+':'')+money(c);
const stamp=t=>{
  const d=new Date(t);
  return d.getUTCDate()+' '+['Sept','Oct'][d.getUTCMonth()-8]+' 2026, '+d.toISOString().slice(11,16)+' UTC';
};
const check=(value,reason)=>{if(!value)result.errors.push(reason)};
function independent(key,rule){
  const base=key==='total'?99900:33300;
  const stream=marks.map(r=>cents(r[key+'_usd']));
  let top=0;
  for(let i=0;i<stream.length;i++){
    if(i&&Date.parse(marks[i].hour_utc)-Date.parse(marks[i-1].hour_utc)>3600000){
      return {missing:new Date(Date.parse(marks[i-1].hour_utc)+3600000).toISOString().slice(0,16)+'Z'};
    }
    top=Math.max(top,stream[i]);
    const hit=rule==='trail_1'?100*top>=101*base&&100*stream[i]<=99*top:100*stream[i]>=(100+Number(rule.at(-1)))*base;
    if(hit)return {time:marks[i].hour_utc,signal:stream[i],next:marks[i+1].hour_utc,after:stream[i+1],net:stream[i+1]-base};
  }
}
withBrowser(async browser=>{
  for(const [width,height] of [[320,760],[1440,900]]){
    const page=await browser.newPage({viewport:{width,height},offline:true,hasTouch:width===320,serviceWorkers:'block'});
    page.setDefaultTimeout(5000);
    await page.route('**/*',r=>r.request().url().split('#')[0]===url?r.continue():r.abort());
    page.on('pageerror',e=>result.errors.push(e.message));
    await page.goto(url+'#bees');
    await page.waitForSelector('html[data-ready=yes]');
    if(hypothetical){
      result.inMemoryChange='Snap pointers within the solid 4px peak circle to the exact center.';
      await page.evaluate(()=>{
        const container=document.getElementById('chart');
        for(const handler of ['onpointerdown','onpointermove']){
          const original=container[handler];
          container[handler]=event=>{
            const marker=container.querySelector('[data-high]');
            if(marker){
              const b=marker.getBoundingClientRect(),cx=b.x+b.width/2,cy=b.y+b.height/2;
              if(Math.hypot(event.clientX-cx,event.clientY-cy)<=4)return original({clientX:cx,clientY:cy});
            }
            return original(event);
          };
        }
      });
    }
    check(await page.locator('#summary').getAttribute('data-study')==='bees',width+' direct fragment');
    for(const key of cases){
      const id=width+'/'+key;
      const peak=peaks.find(r=>r.series===key), snapshot=snapshots.find(r=>r.series===key);
      const prices=marks.map(r=>cents(r[key+'_usd']));
      const highest=Math.max(...prices), idx=prices.indexOf(highest);
      check(+peak.peak===highest&&marks[idx].hour_utc===peak.peak_utc,id+' source high');
      if(key!=='total'){
        const row=page.locator('[data-peak='+key+']');
        if(width===320)await row.tap();else await row.press('Enter');
        check(await row.evaluate(e=>document.activeElement===e),id+' row focus');
      }
      const record=await page.evaluate(()=>{
        const q=s=>document.querySelector(s), all=s=>Array.from(document.querySelectorAll(s));
        const c=q('#chart circle[data-high]');
        const p=all('#chart path.balance-path').flatMap(el=>el.getAttribute('d').match(/[\d.]+/g).map(Number));
        const pairs=p.filter((_,i)=>i%2===0).map((v,i)=>[v,p[i*2+1]]);
        return {selected:q('#view').value,pressed:all('[data-peak][aria-pressed=true]').map(e=>e.dataset.peak),
                heading:q('#topHour').textContent,readout:q('#readout').textContent,
                rows:Object.fromEntries(all('[data-peak]').map(r=>[r.dataset.peak,[...r.querySelectorAll('strong')].map(s=>s.textContent)])),
                marker:[+c.dataset.high,+c.getAttribute('cx'),+c.getAttribute('cy')],
                vertex:pairs.reduce((a,b)=>b[1]<a[1]?b:a),highestIndex:pairs.findIndex(v=>v[1]===Math.min(...pairs.map(t=>t[1]))),
                documentWidth:document.documentElement.scrollWidth};
      });
      check(record.pressed.length===1&&record.pressed[0]===key&&record.selected===key,id+' active series');
      check(record.marker[0]===Date.parse(peak.peak_utc)/1000&&record.highestIndex===idx&&
            record.marker.slice(1).every((v,i)=>v===record.vertex[i]),id+' peak position');
      check(record.heading.includes(stamp(peak.peak_utc))&&record.readout.includes(money(highest)),id+' peak label');
      check(record.documentWidth===width,id+' overflow');
      for(const alt of cases){
        const p=peaks.find(r=>r.series===alt),same=cents(marks[idx][alt+'_usd']);
        const expected=[money(same),money(+p.peak),money(+p.last),p.above+' / 632'];
        check(same===+snapshot[alt]&&record.rows[alt].slice(1).join('|')===expected.join('|'),id+' snapshot '+alt);
      }
      await page.locator('#chart').scrollIntoViewIfNeeded();
      const b=await page.locator('#chart circle[data-high]').boundingBox();
      const x=b.x+b.width/2,y=b.y+b.height/2;
      const hits=[];
      for(const px of [x,Math.round(x),Math.round(x)-2,Math.round(x)+2]){
        if(width===320)await page.touchscreen.tap(px,y);else await page.mouse.click(px,y);
        const text=await page.locator('#tooltip').innerText();
        const ok=text.includes(stamp(peak.peak_utc))&&text.includes(money(highest));
        if(!ok)result.markerMisses.push({id,x,px,text});
        hits.push({x:px,text,ok});
      }
      const exits=[];
      for(const rule of rules){
        const expected=independent(key,rule), d=decisions.find(r=>r.account===key&&r.rule===rule);
        const button=page.locator('#exitRules [data-rule='+rule+']');
        await button.click();
        const row=await page.evaluate(()=>({
          selected:Array.from(document.querySelectorAll('#exitRules [aria-pressed=true]'),e=>e.dataset.rule),
          text:document.querySelector('#exitResult').innerText, verdict:document.getElementById('exitVerdict').textContent,
          width:document.documentElement.scrollWidth}));
        check(row.selected.length===1&&row.selected[0]===rule&&row.width===width,id+' control '+rule);
        if(expected.missing){
          check(expected.missing===d.stopped_at_first_gap_utc&&d.status==='history_gap'&&
            row.text.includes(stamp(expected.missing))&&(row.text.match(/Unknown/g)||[]).length===2,id+' unknown '+rule);
        }else{
          check(expected.time===d.trigger_utc&&expected.next===d.needed_next_utc&&expected.after===cents(d.reading_or_continued_usd)
            &&expected.signal===cents(d.trigger_usd)&&expected.net===cents(d.change_before_ai),id+' source exit '+rule);
          check([money(expected.signal),money(expected.after),stamp(expected.time),stamp(expected.next),signed(expected.net)]
            .every(v=>row.text.includes(v)),id+' rendered exit '+rule);
          check(key==='total'?row.verdict.includes(money(expected.after-4235)):row.verdict.includes('unknown'),id+' model bill '+rule);
        }
        exits.push({rule,...row});
      }
      result.results.push({id,...record,hits,exits});
      console.log(id,'peak center',hits[0].ok,'inside',hits.filter(v=>v.ok).length+'/4','errors',result.errors);
    }
    await page.close();
  }
  const output=path.join(__dirname,preview.replace('.html',hypothetical?'-Peaks-InMemory.json':'-Peaks.json'));
  if(!fs.existsSync(output))fs.writeFileSync(output,JSON.stringify(result,null,2)+'\n',{flag:'wx'});
  console.log(result.results.length,'series checks,',result.markerMisses.length,'marker misses,',result.errors.length,'other errors');
  if(result.errors.length||result.markerMisses.length)process.exitCode=1;
}).catch(e=>{console.error(e);process.exitCode=1});
