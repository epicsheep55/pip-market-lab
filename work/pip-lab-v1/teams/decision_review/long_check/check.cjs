// PIP-183. Inspect only long-study controls and the conversion-cost slider, offline.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {pathToFileURL}=require('node:url'),{withBrowser}=require('../../../../pip-next-lab/lab.cjs');
const name=process.argv[2]||'Lab-893d5b5a5415.html';
if(!/^Lab-[a-f0-9]{12}\.html$/.test(name))throw Error('Versioned local lab file required');
const file=path.join(__dirname,'../../../decision_lab',name),url=pathToFileURL(file).href;
const src=JSON.parse(fs.readFileSync(path.join(__dirname,name.replace('.html','-Arithmetic.json'))));
const sha256=crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
if(src.sources['decision_lab/'+name]!==sha256)throw Error('Verify original arithmetic for this release first');
const result={name,sha256,displays:[],errors:[],warnings:[]};
const titles={Absolute:'Stay positive',Relative:'Beat majors',Keep:'Stay in top 5',Once:'Stop once',Wait:'Reenter later',Hold:'Hold majors'};
const check=(v,msg)=>{if(!v)result.errors.push(msg)};
const dollars=(u,p=4,sign=false)=>{
  const fraction=10**(6-p),units=Math.floor((Math.abs(u)+fraction/2)/fraction);
  return (u<0?'−':sign&&u>0?'+':'')+'$'+(units/10**p).toFixed(p);
};
withBrowser(async browser=>{
  for(const width of [320,390,768,1440]){
    const page=await browser.newPage({viewport:{width,height:840},offline:true,serviceWorkers:'block'});
    page.setDefaultTimeout(5000);
    await page.route('**/*',r=>r.request().url().split('#')[0]===url?r.continue():r.abort());
    page.on('pageerror',e=>result.errors.push(e.message));
    await page.goto(url+'#hold');await page.evaluate(()=>document.fonts.ready);
    const display={width,rows:0,scenarios:0,scales:[],sliders:0,receipts:0,occlusions:[]};
    const states=await page.evaluate(()=>{
      const q=(s,r=document)=>r.querySelector(s),many=(s,r=document)=>[...r.querySelectorAll(s)];
      const click=(k,v)=>q('#'+k+' [data-v='+v+']').click();
      const all=[];
      for(const period of ['early','later'])for(const cost of ['standard','stress'])for(const part of ['full','less']){
        click('years',period);click('longCost',cost);click('remove',part);
        const rows=[];
        for(const b of many('#bars button')){
          b.click();
          const rect=s=>q(s,b).getBoundingClientRect(),track=rect('.scale'),bar=rect('.bar'),center=rect('.centre');
          const visible=bar.width-Math.max(0,Math.min(center.right,bar.right)-Math.max(center.left,bar.left));
          const pseudo=getComputedStyle(q('.bar',b),'::after');
          const marker=[...q('.scale',b).children].find(x=>!x.matches('.bar,.centre'));
          const dot=!!marker||(pseudo.content!=='none'&&parseFloat(pseudo.width)>1);
          rows.push({strategy:b.dataset.v,selected:b.getAttribute('aria-pressed'),label:q('span',b).textContent,
            amount:q('.right',b).textContent,aria:b.getAttribute('aria-label'),balance:q('#longDetail .big').textContent,
            ledger:many('#longDetail dd').map(x=>x.textContent),detail:q('#longDetail .meta').textContent,
            center:center.left-track.left,start:bar.left-track.left,bar:bar.width,visible,dot,
            track:track.width,barClass:q('.bar',b).className,collision:rect('span').right>track.left||rect('.right').left<track.right});
        }
        all.push({period,cost,part,rows,basis:q('#basis').textContent,insight:q('#longInsight').textContent,
          method:q('#hold details').textContent,overflow:document.documentElement.scrollWidth-innerWidth});
      }
      return all;
    });
    for(const {period,cost,part,rows,basis,insight,method,overflow} of states){
      const sid=width+'/'+period+'/'+cost+'/'+part,accounts=src.long[period+'-'+cost];
      const balance=a=>part==='full'?a.final:8000000+a.without_best;
      const values=Object.values(accounts).map(balance),low=Math.min(8000000,...values),high=Math.max(8000000,...values);
      const pad=Math.max(30000,.06*(high-low)),frac=v=>(v-low+pad)/(high-low+2*pad);
      check(rows.length===6&&overflow<=0,sid+' layout');
      check(basis.includes(cost==='standard'?'0.20%':'0.50%')&&basis.includes('$8'),sid+' benchmark');
      for(const strategy of ['Absolute','Relative'])
        check(insight.includes(dollars(balance(accounts[strategy])-balance(accounts.Hold),3,true)),sid+' comparison '+strategy);
      if(period==='early'&&part==='less'&&(basis.includes('gain or loss removed')||method.includes('subtracts the highest net sale')))
        result.errors.push(sid+' caption says a loss is removed when the three Once losses are all kept');
      for(const row of rows){
        const id=sid+'/'+row.strategy,acct=accounts[row.strategy],amount=balance(acct);
        const detail=[dollars(acct.final),dollars(acct.gross,4,true),dollars(acct.fees),
          dollars(8000000+acct.without_best),acct.sales+' / 100 minimum',acct.drawdown.toFixed(2)+'%',String(acct.rejected)];
        check(row.selected==='true'&&row.label===titles[row.strategy]&&row.detail===row.label,id+' selected label');
        check(row.amount===dollars(amount,2)&&row.balance===dollars(amount)&&
          row.aria.includes(dollars(amount))&&row.aria.includes(dollars(amount-8000000,4,true)),id+' amounts');
        check(row.ledger.join('|')===detail.join('|'),id+' ledger');
        const center=frac(8000000)*row.track,end=frac(amount)*row.track;
        check(Math.abs(row.center-center)<1.1&&Math.abs(row.start-Math.min(center,end))<.04&&
          Math.abs(row.bar-Math.max(1,Math.abs(end-center)))<.04,id+' geometry');
        check(row.barClass.includes(amount>=8000000?'good':'bad')&&!row.collision,id+' polarity or collision');
        if(row.visible<1.01&&!row.dot){
          display.occlusions.push({id,amount,bar:row.bar,visible:row.visible});
          (row.visible<=0?result.errors:result.warnings).push(id+' visible bar width '+row.visible);
        }
        display.rows++;
      }
      display.scales.push({scenario:sid,cash:rows[0].center,trackWidth:rows[0].track});
      display.scenarios++;
    }
    await page.locator('.choices a[href="#pools"]').click();
    await page.locator('#costDetail summary').click();
    const slider=page.locator('#price');
    for(const key of ['post_buy','unchanged']){
      await page.locator('#reserveMode button[data-v='+key+']').click();
      await slider.press('Home');
      check(await slider.inputValue()==='0',width+' slider Home');
      await slider.press('ArrowRight');
      check(await slider.inputValue()==='1',width+' one step');
      await slider.press('End');
      check(await slider.inputValue()==='75',width+' slider End');
      const states=await page.evaluate(()=>{
        const q=s=>document.querySelector(s),range=q('#price'),rows=[];
        for(let i=0;i<=75;i++){
          range.value=i;range.dispatchEvent(new Event('input',{bubbles:true}));
          rows.push({value:q('#readout').value,aria:range.getAttribute('aria-valuetext'),text:q('#ratioText').textContent,
            overflow:document.documentElement.scrollWidth-innerWidth,
            cells:[...document.querySelectorAll('#revGrid .cell')].map(c=>[c.firstChild.textContent,
              ...[...c.querySelectorAll('span')].map(s=>s.textContent),c.classList.contains('pos')])});
        }
        return rows;
      });
      for(const [i,r] of states.entries()){
        const id=width+'/'+key+'/'+i, pct=(i/100).toFixed(2)+'%',records=src.conversions[key];
        const passes=records.filter(x=>x.returns[i]>=589000).length;
        check(r.overflow<=0&&r.cells.length===6&&r.value===pct&&r.aria.includes(pct)&&r.text.startsWith(passes+' of 6 '),id+' readout');
        for(const [ridx,c] of r.cells.entries()){
          const x=records[ridx],n=x.returns[i],meets=n>=589000;
          check(c[0]===x.clock+' · '+x.rank&&c[1]===(n/10000).toFixed(4)+'¢'&&c[2]===(meets?'Meets':'Below')&&c[3]===meets,id+' delivery '+ridx);
          display.receipts++;
        }
        display.sliders++;
      }
    }
    const copy=await page.locator('#converter').innerText();
    check(['0.48%','0.46%','59.96¢','58.90¢'].every(x=>copy.includes(x)),width+' threshold explanation');
    result.displays.push(display);
    console.log(width,display.rows,display.receipts,display.occlusions);
    await page.close();
  }
  const dest=path.join(__dirname,name.replace('.html','-Display.json'));
  if(!fs.existsSync(dest))fs.writeFileSync(dest,JSON.stringify(result,null,2)+'\n',{flag:'wx'});
  console.log('Errors',result.errors.length,result.errors.slice(0,14),'warnings',result.warnings.length);
  if(result.errors.length)process.exitCode=1;
}).catch(e=>{console.error(e);process.exitCode=1});
