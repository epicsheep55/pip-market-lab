const fs=require('node:fs'),path=require('node:path'),{pathToFileURL}=require('node:url');
const {withBrowser}=require('../../../../pip-next-lab/lab.cjs');
const name=process.argv[2]||'Lab-e1a569fbae0f.html';
if(!/^Lab-[a-f0-9]{12}\.html$/.test(name))throw Error('Expected versioned file');
const file=path.join(__dirname,'../../../decision_lab',name),url=pathToFileURL(file).href;
const digest=require('node:crypto').createHash('sha256').update(fs.readFileSync(file)).digest('hex');
const src=JSON.parse(fs.readFileSync(path.join(__dirname,name.replace('.html','-Arithmetic.json'))));
if(digest!==src.sources['decision_lab/'+name])throw Error('Digest changed');
const output={name,digest,checks:0,errors:[],small:[]};
withBrowser(async browser=>{
  for(const width of [320,390,768,1440]){
    const page=await browser.newPage({viewport:{width,height:840},offline:true,serviceWorkers:'block'});
    await page.route('**/*',r=>r.request().url().split('#')[0]===url?r.continue():r.abort());
    await page.goto(url+'#hold');await page.evaluate(()=>document.fonts.ready);
    const results=await page.evaluate(()=>{
      const all=[],select=(id,v)=>document.querySelector('#'+id+' [data-v='+v+']').click();
      for(const w of ['early','later'])for(const c of ['standard','stress'])for(const choice of ['full','less']){
        select('years',w);select('longCost',c);select('remove',choice);
        for(const b of document.querySelectorAll('#bars button')){
          const q=s=>b.querySelector(s),m=q('.endmark'),t=q('.scale'),r=q('.centre');
          const box=m.getBoundingClientRect(),track=t.getBoundingClientRect(),white=r.getBoundingClientRect();
          all.push({key:w+'-'+c,choice,mode:b.dataset.v,width:track.width,size:box.width,
            cash:white.left+white.width/2-track.left,x:box.left+box.width/2-track.left,
            drawn:!!m.getClientRects().length&&getComputedStyle(m).visibility==='visible'&&
              +getComputedStyle(m).zIndex>+getComputedStyle(r).zIndex&&
              getComputedStyle(m).backgroundColor===getComputedStyle(q('.bar')).backgroundColor,
            side:m.classList.contains('good')?1:-1});
        }
      }
      return all;
    });
    for(const r of results){
      const acc=src.long[r.key],value=a=>r.choice==='less'?a.without_best+8000000:a.final;
      const values=Object.values(acc).map(value),lo=Math.min(8000000,...values),hi=Math.max(8000000,...values),p=Math.max(30000,(hi-lo)*.06);
      const pos=x=>(x-lo+p)/(hi-lo+p*2)*r.width,end=value(acc[r.mode]);
      if(!r.drawn||r.size<6||Math.abs(pos(end)-r.x)>.03||Math.abs(pos(8000000)-r.cash)>.03||
         r.side!==Math.sign(end-8000000)||r.side!==Math.sign(r.x-r.cash))output.errors.push({width,...r});
      if(Math.abs(r.x-r.cash)<3)output.small.push({viewport:width,end,...r});
      output.checks++;
    }
    await page.close();
  }
  const out=path.join(__dirname,name.replace('.html','-Markers.json'));
  if(!fs.existsSync(out))fs.writeFileSync(out,JSON.stringify(output,null,2)+'\n',{flag:'wx'});
  console.log(output.checks,output.errors.length,output.small.find(s=>s.viewport===320&&s.key==='later-stress'&&s.mode==='Hold'));
  if(output.errors.length)process.exitCode=1;
}).catch(e=>{console.error(e);process.exitCode=1});
