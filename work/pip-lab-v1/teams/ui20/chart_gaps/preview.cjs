const fs = require('node:fs'), path = require('node:path'), crypto = require('node:crypto');
const {withBrowser} = require('../../../../pip-next-lab/lab.cjs');
const {verifyBreaks} = require('./beepath.cjs');
const preview = process.argv[2] || 'View-2dce4bc7731c.html';
if (!/^View-[a-f0-9]+\.html$/.test(preview)) throw Error('Use an archived preview');
const body = fs.readFileSync(path.join(__dirname,'../../../results_room',preview),'utf8');
const books = JSON.parse(body.split(/\r?\n/).find(l=>l.startsWith('const books=')).slice(12).replace(/;$/,''));
const result = {preview,sha256:crypto.createHash('sha256').update(body).digest('hex'),pages:[],errors:[]};
const check = (value, msg)=>{ if(!value)result.errors.push(msg); };
withBrowser(async browser=>{
  for (const [width,height] of [[320,760],[1440,900]]) {
    const ctx=await browser.newContext({viewport:{width,height},hasTouch:width===320,serviceWorkers:'block',offline:true});
    const page=await ctx.newPage();
    await ctx.route('**/*', r=>{result.errors.push('Unexpected request');return r.abort()});
    page.on('pageerror',e=>result.errors.push(e.message));
    await page.setContent(body);
    await page.waitForSelector('html[data-ready="yes"]',{timeout:4000});
    for (const key of ['bees','vibe','breezy','jev']) {
      await page.locator('#cases button[data-case="'+key+'"]').click();
      for(const mode of await page.locator('#view option').evaluateAll(opts=>opts.map(o=>o.value))){
        await page.selectOption('#view',mode);
        for(const fee of key==='bees'?['marks']:['standard','stress']){
          if(fee!=='marks') await page.locator('#fees button[data-fee="'+fee+'"]').click();
          const id=[width,key,mode,fee].join('/');
          const obs=await page.evaluate(()=>{
            const q=s=>document.querySelector(s), all=s=>Array.from(document.querySelectorAll(s));
            const chart=q('#chart'), box=chart.getBoundingClientRect();
            const svg=q('#chart svg'), scale=svg.getScreenCTM().a, rects=all('#chart rect[data-gap]');
            const gaps=rects.map(r=>{const b=r.getBoundingClientRect();return [Number(r.dataset.gap),b.width,b.left+b.width/2,b.top+b.height/2]});
            const ticks=all('#chart text').filter(t=>t.getAttribute('y')>svg.viewBox.baseVal.height-30);
            const space=ticks.slice(1).map((t,i)=>t.getBoundingClientRect().left-ticks[i].getBoundingClientRect().right);
            return {scale, w:box.width, h:box.height, gaps, labels:ticks.map(t=>t.textContent),
                    tickSpacing:Math.min(...space), xOverflow:document.documentElement.scrollWidth-innerWidth,
                    paths:all('#chart path.balance-path').map(p=>p.getAttribute('d')),
                    controls:all('#chart path.control-path').map(p=>p.getAttribute('d')),
                    fills:all('#chart path[fill="url(#wash)"]').map(p=>p.getAttribute('d')),
                    sliderMax:+chart.getAttribute('aria-valuemax'),dates:q('#dates').textContent,
                    chartLabel:chart.getAttribute('aria-valuetext'),end:q('#end').textContent,
                    desc:q('#moneyLabel').textContent,readout:q('#readout').textContent};
          });
          const x=books[key][mode][fee],step=key==='breezy'||key==='jev';
          const values = p=>p.match(/[\d.]+/g).map(Number);
          const vertices = p=>values(p).filter((_,i)=>i%2===0);
          const runs=obs.paths.map(vertices);
          const xs=runs.flat();
          const first=xs[0], last=xs.at(-1), span=last-first;
          const low=x.ys[0][0], high=x.ys.at(-1)[0];
          const xerror=Math.max(...xs.map((px,i)=>Math.abs(px-first-span*(x.ys[i][0]-low)/(high-low))));
          check(obs.xOverflow===0 && obs.tickSpacing>0,id+' overflow or tick collision');
          check(xs.length===x.ys.length && obs.sliderMax===xs.length-1 && xerror<0.001,id+' x vertices');
          check(obs.controls.length===(key==='vibe'?1:0),id+' control visibility');
          check(obs.controls.every(p=>JSON.stringify(vertices(p))===JSON.stringify(xs)),id+' control alignment');
          check(obs.paths.every((p,i)=>obs.fills[i].startsWith(p))&&obs.paths.length===obs.fills.length,id+' fill continuity');
          if(step)check((obs.paths[0].match(/H/g)||[]).length===xs.length-1&&(obs.paths[0].match(/V/g)||[]).length===xs.length-1,id+' step count');
          const row={id,chartWidth:obs.w,plotWidth:span*obs.scale,runs:runs.map(r=>r.length),maxXError:xerror,
                     minLabelSpace:obs.tickSpacing,labels:obs.labels,dates:obs.dates,end:obs.end,desc:obs.desc,lastTooltip:obs.chartLabel};
          if(key==='bees'){
            check(verifyBreaks(runs,0.001).fullGrid,id+' gap timing');
            row.gaps=[];
            for(const [hours,pixels,mx,my] of obs.gaps){
              await page.mouse.move(mx,my);
              const tip=await page.locator('#tooltip').innerText();
              check(tip.includes('unknown')&&Math.abs(pixels-row.plotWidth*hours/720)<.01,id+' gap '+hours);
              const item={hours,pixels,tip};
              if(width===320 && mode==='total'){
                await page.touchscreen.tap(mx,my);
                item.tapTip=await page.locator('#tooltip').innerText();
              }
              row.gaps.push(item);
            }
            if(mode==='total')console.log(JSON.stringify(row));
          }
          result.pages.push(row);
        }
      }
    }
    await ctx.close();
  }
  const out=path.join(__dirname,preview.replace('.html','-Geometry.json'));
  const bytes=JSON.stringify(result,null,2)+'\n';
  if(!fs.existsSync(out))fs.writeFileSync(out,bytes,{flag:'wx'});
  console.log('checks',result.pages.length,'errors',result.errors,'minLabelSpace',Math.min(...result.pages.map(o=>o.minLabelSpace)));
  if(result.errors.length)process.exitCode=1;
}).catch(e=>{console.error(e);process.exitCode=1});
