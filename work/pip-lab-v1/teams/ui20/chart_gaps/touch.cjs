// Reproduce first-pointer and header overflow problems on the saved preview.
// Test two possible fixes on a disposable in-memory copy for the initial preview only.
const fs = require('node:fs'),path = require('node:path');
const {withBrowser} = require('../../../../pip-next-lab/lab.cjs');
const original='View-2dce4bc7731c.html', preview=process.argv[2]||original;
if(!/^View-[a-f0-9]+\.html$/.test(preview)) throw Error('Use a local preview');
const body=fs.readFileSync(path.join(__dirname,'../../../results_room',preview),'utf8');
const modes={saved:body};
if(preview===original)modes.hypothetical=body
  .replace('thead{display:block;position:absolute;', 'thead{display:block;position:absolute;width:1px;');
const results=[];
withBrowser(async browser=>{
  for(const [mode,html] of Object.entries(modes)){
    const page=await browser.newPage({viewport:{width:320,height:760},hasTouch:true,offline:true,serviceWorkers:'block'});
    await page.route('**/*',r=>r.abort());
    await page.setContent(html);
    await page.waitForSelector('html[data-ready=yes]',{timeout:5000});
    if(mode==='hypothetical')await page.evaluate(()=>{
      const chart=document.getElementById('chart');
      chart.addEventListener('pointerdown',()=>chart.focus({preventScroll:true}),{capture:true});
    });
    for(const action of ['tap','click'])for(const hours of [15,76]){
      await page.click('[data-case=bees]');
      const gap=await page.locator('rect[data-gap="'+hours+'"]').boundingBox();
      const before=await page.evaluate(()=>({width:document.documentElement.scrollWidth,
        headerRight:document.querySelector('#receipts thead').getBoundingClientRect().right,
        unfocused:document.activeElement!==document.getElementById('chart')}));
      const tips=[];
      for(let n=0;n<2;n++){
        const x=gap.x+gap.width/2,y=gap.y+gap.height/2;
        if(action==='tap')await page.touchscreen.tap(x,y); else await page.mouse.click(x,y);
        tips.push(await page.locator('#tooltip').innerText());
      }
      const pass=before.width===320&&before.unfocused&&tips.every(t=>/unknown/i.test(t));
      const entry={mode,action,hours,...before,tips,pass};
      results.push(entry);
      console.log(mode,action,hours,before.width,tips[0].replace('\n',' '),pass);
      if(!pass&&(mode==='hypothetical'||preview!==original))process.exitCode=1;
    }
    await page.close();
  }
  const out=path.join(__dirname,preview.replace('.html','-Touch.json'));
  if(!fs.existsSync(out))fs.writeFileSync(out,JSON.stringify(results,null,2)+'\n',{flag:'wx'});
}).catch(e=>{console.error(e);process.exitCode=1});
