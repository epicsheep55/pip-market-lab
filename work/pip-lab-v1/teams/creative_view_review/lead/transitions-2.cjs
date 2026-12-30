// Verify all 120 one-button changes against the frozen UTC timing and accounting.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {fileURLToPath,pathToFileURL}=require('node:url');
const {createHash}=require('node:crypto');
const {withBrowser}=require('../../../../pip-next-lab/lab.cjs');
const id=process.argv[2];
assert.match(id,/^[0-9a-f]{12}$/);
const lab=path.resolve(__dirname,'../../..'),root=path.resolve(lab,'../..');
const file=path.join(lab,'creative_view','Panel-'+id+'.html');
const url=pathToFileURL(file).href;
const sha=data=>createHash('sha256').update(data).digest('hex');
const fileHash=name=>sha(fs.readFileSync(name));
const {states}=require('./Schedules.json'),route=require('./Matrix.json').button_route;
const receipt={preview:fileHash(file),checker:fileHash(__filename),route:fileHash(path.join(__dirname,'Matrix.json')),
               sources:{},screens:[],errors:[]};
assert.equal(receipt.preview.slice(0,12),id);
const names={Keep:'Keep',Replace:'Replace',Reset:'Reset',Hold:'Hold three',BTC:'Hold BTC'};
const money=(v,decimals=6)=>Math.abs(v/1e6).toFixed(decimals);
const micro=t=>Math.round(Number(t.replaceAll('−','-').replace(/[+$,]/g,''))*1e6);
async function screen(browser,width){
  const ctx=await browser.newContext({offline:true,serviceWorkers:'block',locale:'en-US',timezoneId:'America/Los_Angeles',
      viewport:{width,height:840},colorScheme:'dark',reducedMotion:'reduce'});
  try{
    await ctx.route('**/*',r=>{
      if(r.request().url()===url&&r.request().method()==='GET')return r.continue();
      receipt.errors.push([width,'unexpected resource']);return r.abort();
    });
    const page=await ctx.newPage();
    page.on('pageerror',()=>receipt.errors.push([width,'page error']));
    await page.goto(url);
    await page.waitForSelector('html[data-ready=yes]',{timeout:7500});
    const observed=await page.evaluate(sequence=>{
      const root=document;
      const controls=['window','cost','mode'];
      const $=s=>root.querySelector(s), all=s=>Array.from(root.querySelectorAll(s));
      const ids=['balance','change','sales','gain','costs','net','win','drawdown','without','declines','lead','mainKey',
                 'otherKey','reason','insight','method','evidence','vote','priceHint','sizing','stressReason','chartData'];
      const snapshots=[],fields={};
      const unique=Object.create(null);
      for(const [j,key] of sequence.entries()){
        if(j){
          const prev=sequence[j-1].split('/'),to=key.split('/');
          const at=prev.findIndex((x,i)=>x!==to[i]);
          const slider=$('#chart');
          slider.dispatchEvent(new KeyboardEvent('keydown',{key:'Home',bubbles:true,cancelable:true}));
          if(slider.getAttribute('aria-valuenow')!=='0')throw Error('Home failed');
          $('button[data-'+controls[at]+'="'+to[at]+'"]').click();
        }
        const chosen=controls.map(c=>all('button[data-'+c+'][aria-pressed=true]').map(b=>b.dataset[c]).join('|')).join('/');
        const out=Object.fromEntries(ids.map(i=>[i,$('#'+i).textContent.trim()]));
        const chart=$('#chart');
        out.maximum=chart.getAttribute('aria-valuemax');out.index=chart.getAttribute('aria-valuenow');
        out.value=chart.getAttribute('aria-valuetext');out.chosen=chosen;
        out.closedLabel=$('#sales').nextElementSibling.textContent.trim();out.overflow=document.documentElement.scrollWidth-innerWidth;
        out.headings=all('[data-mode]').map(e=>[e.dataset.mode,e.getAttribute('aria-label'),e.querySelector('span').textContent]);
        out.sizes=all('#sizes > div').map(d=>d.textContent);
        const fingerprints=all('#chart path').map(el=>el.getAttribute('d'));
        const identity=JSON.stringify([out,fingerprints]);
        if(!unique[key]){unique[key]=identity;fields[key]=out;}
        snapshots.push([key,chosen,unique[key]===identity]);
      }
      const links=all('a[href]').map(a=>[a.textContent.trim(),a.href,a.getAttribute('href')]);
      const anchors=links.filter(l=>l[2].startsWith('#')).map(l=>[l[2],!!document.getElementById(l[2].slice(1))]);
      return {fields,snapshots,links,anchors,cards:all('#ideas article').map(a=>a.innerText),body:document.body.innerText.includes('62¢')};
    },route);
    const note=(key,detail)=>receipt.errors.push([width,key,detail]);
    assert.equal(observed.snapshots.length,121);
    assert.equal(Object.keys(observed.fields).length,20);
    for(const [key,chosen,equal] of observed.snapshots){
      if(key!==chosen)note(key,'wrong selected controls '+chosen);
      if(!equal)note(key,'same controls differ with predecessor');
    }
    for(const [key,fields] of Object.entries(observed.fields)){
      const [w,c,m]=key.split('/');
      const s=states[key],alt=states[w+'/'+(c==='standard'?'stress':'standard')+'/'+m];
      const reference= ['Hold','BTC'].includes(m)?'Keep':'Hold';
      const opp=states[w+'/'+c+'/'+reference];
      const compare=(test,label)=>{if(!test)note(key,label)};
      compare(Math.abs(micro(fields.balance)-s.final)<=50,'ending money');
      compare(micro(fields.gain)===s.gross && micro(fields.costs)===-s.fees && micro(fields.net)===s.net,'gross, costs and net');
      compare(micro(fields.without)===s.without_best_net,'best removed');
      compare(fields.win===s.wins+' of '+s.sales && Number(fields.sales)===s.sales,'sale count');
      compare(fields.declines===(s.declined_tickets?s.declined_tickets+' on '+s.declined_mondays+' dates':'0'),'refusal count');
      compare(fields.evidence.includes(s.number_entry_dates+' entry') && fields.evidence.includes(alt.sales+(alt.sales===1?' sale.':' sales.')) &&
              fields.evidence.includes(money(alt.final,4)), 'entry dates or alternate costs');
      compare(fields.closedLabel===(s.sales===1?'closed sale':'closed sales'),'singular sale count');
      if(s.sales===1)compare(fields.vote.includes('1 sale.') && fields.evidence.startsWith('1 sale from 1 entry date.'),'singular announcement');
      compare(fields.mainKey===names[m] && fields.otherKey===names[reference],'legend');
      compare(fields.vote.includes(names[m]) && fields.vote.includes(money(s.final)),'announcement');
      compare(+fields.maximum===s.daily_closes-1&&fields.maximum===fields.index,'date reset');
      compare(fields.value.includes(names[m]+' $'+money(s.final)) && fields.value.includes(names[reference]+' $'+money(opp.final)) &&
              fields.value.includes(w==='early'?'31 Dec 2023 UTC':'30 Nov 2026 UTC'),'chart end date or reference');
      compare(fields.overflow===0,'overflow '+fields.overflow);
      for(const [candidate,label,price] of fields.headings){
        const item=states[w+'/'+c+'/'+candidate];
        compare(label.includes(names[candidate])&&label.includes(money(item.final)) && Math.abs(micro(price)-item.final)<=5000,'comparison control '+candidate);
      }
    }
    for(const [anchor,ok] of observed.anchors)if(!ok)note(anchor,'missing local anchor');
    for(const [label,href,original] of observed.links){
      if(original.startsWith('#'))continue;
      if(!href.startsWith('file:')){note(label,'unexpected URL');continue;}
      const p=fileURLToPath(href);
      const relative=path.relative(root,p).replaceAll('\\','/');
      assert.ok(!relative.startsWith('..') && !path.isAbsolute(relative));
      if(!fs.existsSync(p)){note(relative,'missing');continue;}
      receipt.sources[relative]=fileHash(p);
    }
    if(!receipt.cards)receipt.cards=observed.cards;
    receipt.screens.push({width,changes:observed.snapshots.length-1,labels:observed.fields,
       anchors:observed.anchors,links:observed.links.length,states:Object.keys(observed.fields).length});
    console.log(width,observed.snapshots.length-1,'directed changes',receipt.errors.length,'issues so far');
  } finally {await ctx.close();}
}
withBrowser(async browser=>{
  await screen(browser,390);
  await screen(browser,1440);
  const dest=path.join(__dirname,'Transitions-'+id+'.json'),body=JSON.stringify(receipt,null,2)+'\n';
  if(fs.existsSync(dest))assert.ok(fs.readFileSync(dest,'utf8')===body,'Retain previous receipt');
  else fs.writeFileSync(dest,body,{flag:'wx'});
  console.log('local references',Object.keys(receipt.sources).length,'cards',receipt.cards.length,JSON.stringify(receipt.errors.slice(0,10)));
  if(receipt.errors.length)process.exitCode=1;
}).catch(e=>{console.error(e.stack.slice(0,450));process.exitCode=1});
