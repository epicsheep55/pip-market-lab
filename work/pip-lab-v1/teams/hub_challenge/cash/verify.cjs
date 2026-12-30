'use strict';
// Usage from project root: node work/pip-lab-v1/teams/hub_challenge/cash/verify.cjs relative/file.html fullsha256 [--check]
// Only the reviewed local headless helper opens pages. Tests inspect rendered DOM, never page variables.
const {seal,reference,budget}=require('./ledger.cjs');
const {fs,path,assert,digest,target,withBrowser,local}=require('../../profit_review/browser.cjs');
const {fileURLToPath}=require('node:url');
const [relative,pin,flag,...rest]=process.argv.slice(2);
assert(!rest.length && (!flag || flag==='--check'));
const test=target(relative,pin);
const root=path.resolve(__dirname,'../../../../..');
const short=pin.slice(0,12);
const beforeDatedInvoice=[
  '1268dc89e91718ffa63bcbe8a84da76b520d6eecb9b27fe8cef5ac2b212dd68a',
  '68a5f9149b2ad7d18776a6ef0b007fac63d1f87383201b4085a6fb1159ceffee'
].includes(pin);
const saved=path.join(__dirname,'Receipt-'+short+'.json');
const scripts=Object.fromEntries(['ledger.cjs','verify.cjs'].map(s=>[s,digest(path.join(__dirname,s))]));
const usd=(n,places=0)=>'$'+n.toLocaleString('en-US',{minimumFractionDigits:places,maximumFractionDigits:places});
const decimal=(x,n)=>x.toFixed(n)+'%';
const signMinus='\u2212';
const issues=new Map(), suggestions=new Map();
const report={task:'PIP-242',utc:new Date().toISOString(),html:path.relative(root,test.p).replaceAll('\\','/'),
  sha256:pin,scripts,reference,displays:[]};
function record(map,key,detail) {
  if (!map.has(key)) map.set(key,{detail,count:0});
  map.get(key).count++;
}
function check(summary,condition,key,detail) {
  summary.assertions++;
  if (!condition) record(issues,key,detail);
}
function equal(summary,actual,expected,key) {
  check(summary,actual===expected,key,{actual,expected});
}
function words(summary,actual,pattern,key) {
  check(summary,pattern.test(actual),key,{actual,pattern:String(pattern)});
}
function results(map) {
  return Object.fromEntries([...map.entries()].map(([k,v])=>[k,v]));
}
async function inspect(page,width,height) {
  const d={width,height,assertions:0,combinations:0,scenarios:{},defaults:{},history:null,creative:null};
  const same=(a,b,key)=>equal(d,a,b,key);
  const ok=(cond,key,detail)=>check(d,cond,key,detail);
  const expect=(actual,re,key)=>words(d,actual,re,key);
  const open=async id=>{
    await page.locator('a[href="#'+id+'"]').first().click();
    await page.locator('#'+id).waitFor({state:'visible'});
  };
  const options=id=>page.locator('#'+id+' option').evaluateAll(os=>os.map(o=>[o.value,o.textContent.trim()]));
  const choice=async (id,v)=>{
    const picked=await page.selectOption('#'+id,String(v));
    same(picked.join(),String(v),id+' selected');
  };
  const getText=sel=>page.locator(sel).innerText().then(t=>t.replace(/\s+/g,' ').trim());
  await open('target');
  const base=await getText('#target .introBox');
  expect(base,/\$48,000.*one year/i,'Annual gain label');
  expect(base,/\$4,000 monthly/i,'Payout label');
  expect(base,/no additional deposits or taxes/i,'Annual assumptions');
  expect(base,/eleven months unfunded/i,'Timing caveat');
  const locked=await getText('#target .paircols article:nth-child(2)');
  expect(locked,/\$40,000.*fixed starting amount/i,'Fixed reserve budget');
  expect(locked,/reserve earning zero.*private holding paying nothing/i,'Income from reserve and private holding');
  expect(locked,/public return for \$88k total.*public return for \$88k available/i,'Reserve labels');
  const capOptions=await options('capital');
  const ids=['protected','private'];
  const costOptions=[...new Set(budget.choices.map(r=>r.reserve_pct))];
  const lockOptions=[...new Set(budget.choices.map(r=>r.locked_pct))];
  const cmpOpts=async (name,actual,expected)=>same(JSON.stringify(actual),JSON.stringify(expected),name+' menu');
  await cmpOpts('capital',capOptions,budget.growth.map(r=>[String(r.opening_usd),usd(r.opening_usd)]));
  for(const [i,vals] of [costOptions,lockOptions].entries()) {
    await cmpOpts(ids[i],await options(ids[i]),vals.map(v=>[String(v),usd(v*400)]));
  }
  const budgetSnapshot=()=>page.evaluate(()=>{
    const find=k=>document.getElementById(k);
    const text=k=>{
      const el=find(k);
      if(!el||!el.getClientRects().length||getComputedStyle(el).visibility==='hidden') return null;
      return el.innerText.trim();
    };
    const keys=['yearRate','flatRate','hurdleText','basis','liquid','freeSum','cashSum','privateSum','liquidityNote'];
    const fields=Object.fromEntries(keys.map(k=>[k,text(k)]));
    const rect=document.querySelector('#target .bar').getBoundingClientRect();
    const bars=['barFree','barCash','barLock'].map(k=>100*find(k).getBoundingClientRect().width/rect.width);
    const controls=['capital','protected','private'].map(k=>Number(find(k).value));
    return {fields,bars,controls};
  });
  const start=await budgetSnapshot();
  d.defaults.budget=start.controls;
  same(start.controls.join(','),'40000,0,10','Initial growth and reserve choices');
  function assess(snapshot,g,r) {
    const {fields:f,bars,controls}=snapshot;
    same(controls.join(','),[g.opening_usd,r.reserve_pct,r.locked_pct].join(','),'Independent control values');
    same(f.yearRate,g.annual_pct+'%','Annual rate');
    same(f.flatRate,g.payout_monthly_pct+'%','Monthly payout percentage');
    ok(f.hurdleText?.includes(usd(g.reinvest_close_usd)),'Retained end value',f.hurdleText);
    ok(f.hurdleText?.includes(decimal(g.payout_effective_annual_pct,2)),'Reinvested monthly return',f.hurdleText);
    if (/payout rate instead would require/i.test(f.hurdleText)) {
      record(issues,'Annual equivalent called a required return',{wording:f.hurdleText,retainedHurdle:f.yearRate});
    }
    same(f.basis,decimal(r.at_cost_pct,2),'Book value hurdle');
    same(f.liquid,decimal(r.cash_pct,2),'Cash hurdle');
    same(f.freeSum,usd(r.public_usd)+' public','Public amount');
    same(f.cashSum,usd(r.reserve_usd)+' reserve','Reserve amount');
    same(f.privateSum,usd(r.locked_usd)+' private','Private amount');
    ok(f.liquidityNote?.includes(usd(r.available_at_cost_threshold_usd)+' available'),'Available cash at book value hurdle',f.liquidityNote);
    expect(f.liquidityNote,/purchase price.*cash and the sale of public investments only/i,'Cash excludes private stake');
    const percentages=[r.public_usd/400,r.reserve_pct,r.locked_pct];
    bars.forEach((v,i)=>ok(Math.abs(v-percentages[i])<0.05,'Rendered allocation segment '+i,{actual:v,expected:percentages[i]}));
    ok(Math.abs(bars.reduce((a,b)=>a+b,0)-100)<0.1,'Rendered allocation total',bars);
  }
  assess(start,budget.growth[0],budget.choices.find(r=>r.reserve_pct===0&&r.locked_pct===10));
  for (const g of budget.growth) {
    await choice('capital',g.opening_usd);
    let used=null;
    for (const r of budget.choices) {
      if (used!==r.reserve_pct) {await choice('protected',r.reserve_pct); used=r.reserve_pct;}
      await choice('private',r.locked_pct);
      assess(await budgetSnapshot(),g,r);
      d.combinations++;
    }
  }
  const section=page.locator('#target article').filter({has:page.locator('table.ledger')});
  const intro=(await section.innerText()).replace(/\s+/g,' ');
  const history=reference.history;
  const rows=await section.locator('tbody tr').evaluateAll(tr=>tr.map(r=>[...r.cells].map(c=>c.innerText.trim())));
  for(const [i,rule] of ['adaptive','equal'].entries()) {
    const expected=history[rule], label=rule==='adaptive'?'Adaptive industries':'Equal shares each month';
    same(rows[i]?.[0],label,'Industry rule '+i);
    same(rows[i]?.[1],expected.all+' of '+expected.starts,'Paid all 120 '+rule);
    same(rows[i]?.[2],expected.kept+' of '+expected.starts,'Kept pre-spending wealth '+rule);
  }
  const h=history.signal;
  const keys=[history.adaptive.starts+' simulated 30-year', 'median '+h.years+' years', '$48,000 in a rolling year',
    h.observable+' starts with five years',h.paid+' paid every month',h.retained===1?'One kept the balance':h.retained+' kept the balance'];
  for(const key of keys) ok(intro.includes(key),'Industry trigger '+key,intro);
  expect(intro,/wait 20 years, then spend for 10.*all 120 payments/i,'Industry horizon');
  expect(intro,/overlapping histories|histories share years/i,'Industry periods overlap');
  expect(intro,/\$4,000 monthly.*immediate/i,'Industry cash timing');
  expect(intro,/0\.20?% each side.*before tax/i,'Industry assumptions');
  expect(intro,/just before spending/i,'Industry capital reference');
  expect(intro,/not forecasts/i,'Industry likelihood caveat');
  if (!intro.includes('$40,000')) record(suggestions,'State the fixed $40,000 launch amount beside the long-history table','The capital control does not change that table.');
  d.history={rows,summary:intro};
  await open('creative');
  const idsSeen=await options('scenario');
  d.defaults.scenario=await page.inputValue('#scenario');
  same(d.defaults.scenario,'original','Default historical example');
  same(idsSeen.map(r=>r[0]).sort().join(),Object.keys(reference.scenarios).sort().join(),'Scenario list');
  const names=Object.fromEntries(idsSeen);
  for (const [id,pattern] of Object.entries({original:/Jan 2017/,cash_rolling:/best 12 months/,cash_calendar:/best calendar year/,higher_costs:/higher costs/,fresh_2021:/Jan 2021/})) {
    expect(names[id],pattern,'Scenario label '+id);
  }
  const introText=await getText('#creative .introBox');
  expect(introText,/historical.*QQQ/i,'Historical fund');
  expect(introText,/\$2,000 a month of take-home income.*five years.*\$40,000.*other \$2,000/i,'Hybrid cash assumptions');
  expect(introText,/portfolio gain \/ month.*spending \/ month/i,'Gain and spending labels');
  const snapshot=()=>page.evaluate(()=>{
    const text=el=>el&&el.getClientRects().length&&getComputedStyle(el).visibility!=='hidden'?el.innerText.replace(/\s+/g,' ').trim():null;
    const ids=['hDates','hPeriod','hAvg','hPaid','hGain','hAllocated','hFinal','hDirect','hRelease','hTotal','hDrop','hWhy'];
    const obj=Object.fromEntries(ids.map(k=>[k,text(document.getElementById(k))]));
    const rows=[...document.querySelectorAll('#creative dl dt')].map(el=>[text(el),text(el.nextElementSibling)]);
    return {...obj,rows,note:text(document.querySelector('#creative .introBox p.sm')),selected:document.getElementById('scenario').value};
  });
  const first=await snapshot();
  for (const id of Object.keys(reference.scenarios)) {
    const s=reference.scenarios[id];
    await choice('scenario',id);
    const x=await snapshot();
    if(id==='original')same(JSON.stringify(x),JSON.stringify(first),'Initial values before any scenario change');
    same(x.selected,id,'Active cash case');
    same(x.hDates,s.months+' months through Jun 2026',id+' full months');
    same(x.hPeriod,s.spendMonths+' spending months',id+' spending months');
    const ledger=Object.fromEntries(x.rows);
    same(ledger['Starting capital'],usd(s.capital),id+' starting capital');
    same(ledger['Additional deposits'],usd(s.deposits),id+' separate deposits');
    same(x.hAvg,usd(s.average,2),id+' investment average');
    same(x.hPaid,usd(s.paidAverage,2),id+' actual available average');
    same(x.hGain,'+'+usd(s.gain,2),id+' investment gain');
    same(x.hAllocated,signMinus+usd(s.allocated,2),id+' allocations');
    same(x.hFinal,usd(s.ending,2),id+' account balance');
    same(x.hDirect,usd(s.outside),id+' outside spending');
    same(x.hDrop,signMinus+decimal(s.dropPct,1),id+' peak drop');
    same(ledger['Investment gain after costs'],x.hGain,id+' gain label');
    same(ledger['Allocated to spending'],x.hAllocated,id+' allocation label');
    same(ledger['Account after allocations'],x.hFinal,id+' closing label');
    same(ledger['Outside earnings spent'],x.hDirect,id+' outside income label');
    same(ledger['Biggest account drop'],x.hDrop,id+' decline label');
    same(x.hRelease,usd(s.released),'Visible investment releases');
    same(x.hTotal,usd(s.available),'Visible cash available including earnings');
    if(x.hRelease!==null) same(ledger['Released from investments¹'],x.hRelease,id+' release label');
    if(x.hTotal!==null) same(ledger['Total spending money available']??ledger['Total released for spending'],x.hTotal,id+' total cash label');
    expect(x.note,/first five years have no distributions/i,'No spend during savings');
    expect(x.note,/one-month.*delay/i,'Delay named');
    ok(x.note?.includes(usd(s.pending)+' pending'),'Final allocation remains pending',x.note);
    ok(x.note?.includes('first spending month '+usd(s.gap)+' short'),'First bill is short',x.note);
    expect(x.hWhy,/before personal investment taxes and currency conversion/i,'Tax and FX exclusions');
    if (id==='original') {
      ok(x.hWhy?.includes(usd(Math.round(-s.worstRolling))),'Worst rolling loss',x.hWhy);
      expect(x.hWhy,/selected after seeing/i,'Retrospective example');
    }
    if (id==='cash_rolling') expect(x.hWhy,/June 2025 through May 2026.*hindsight/i,'Best rolling period');
    if (id==='cash_calendar') expect(x.hWhy,/2025.*calendar year.*hindsight/i,'Best calendar year');
    if (id==='higher_costs') expect(x.hWhy,/higher.*costs.*below \$4,000/i,'Cost stress');
    if (id==='fresh_2021') expect(x.hWhy,/six spending months.*overlap/i,'Shorter overlapping test');
    const {rows,...displayed}=x;
    d.scenarios[id]=displayed;
  }
  await choice('scenario','original');
  same(JSON.stringify(await snapshot()),JSON.stringify(first),'No stale fields after changing scenarios');
  const authored=await getText('#creative > article');
  const cards=await page.locator('#creative .workGrid > div').evaluateAll(els=>els.map(el=>el.innerText.replace(/\s+/g,' ')));
  const service=reference.services, offer=cards[0];
  ok(offer.includes(service.trials.toLocaleString('en-US')),'Eligible monthly trials',offer);
  ok(offer.includes(usd(service.margin,2)),'Strict surplus',offer);
  ok(/unpaid vendor invoice/i.test(offer)&&offer.includes(usd(service.missedInvoice,2)),
    'Distinguish one unpaid vendor invoice from one lost first payment',
    {wording:offer,missedInvoice:service.missedInvoice,oneFewerFirstPayment:service.oneFewerPayment});
  if (!/\b52[- ]hour/i.test(offer)) record(suggestions,'Name the 52-hour service case',
    {reason:'Continuing clients at identical traffic have a different surplus.',continuingMargin:service.continuingMargin});
  const invoice=reference.datedInvoice;
  if (beforeDatedInvoice) {
    expect(cards[1],/two distinct payments.*one approved delivery.*new refund.*no cash/i,'Duplicate invoice evidence');
  } else {
    expect(offer,/six three-month clients.*52 hours.*60,000.*\$4,000/i,'Service case assumptions');
    ok(cards[1].includes(usd(invoice.spendMillions)+' million'),'Invoice review turnover',cards[1]);
    ok(cards[1].includes(usd(invoice.retained,2)+' before '+usd(invoice.cost)),'Fee before direct costs and labor',cards[1]);
    expect(cards[1],/historical recovery rate.*flagged row alone earns nothing/i,'Conditional cash recovery');
    d.invoiceLinks=[];
    for(const [selector,filename,expected] of [
      ['#creative .workGrid > div:nth-child(2) a','README.md',invoice.studyDigest],
      ['#creative a[href$="/evidence_business/LeadCheck.html"]','LeadCheck.html',invoice.screenDigest]
    ]) {
      const a=page.locator(selector);
      const correct=await a.count()===1 && await a.isVisible();
      ok(correct,'Dated invoice evidence link '+filename,selector);
      if (!correct) continue;
      const url=new URL(await a.getAttribute('href'),test.href);
      const dest=path.resolve(__dirname,'../../evidence_business',filename);
      const good=url.protocol==='file:'&&!url.host&&!url.search&&!url.hash&&fileURLToPath(url)===dest;
      ok(good,'Dated invoice destination '+filename,filename);
      if(good) {
        same(digest(dest),expected,'Dated invoice link digest '+filename);
        d.invoiceLinks.push({label:await a.innerText(),relative:path.relative(root,dest).replaceAll('\\','/'),sha256:expected});
      }
    }
  }
  expect(cards[2],/synthetic.*free check matched.*second copy of the original/i,'Editorial controls');
  expect(authored,/no verified buyers/i,'Unverified buyers');
  expect(authored,/working time.*invented demand.*\$0 to the portfolio/i,'Synthetic service proceeds excluded');
  d.creative=cards;
  return d;
}
async function main() {
  await withBrowser(async browser=>{
    for (const [width,height] of [[1260,900],[390,844]]) {
      report.displays.push(await local(browser,test,width,height,page=>inspect(page,width,height)));
    }
  });
  seal();
  assert.equal(digest(test.p),pin);
  for (const [file,hash] of Object.entries(scripts)) assert.equal(digest(path.join(__dirname,file)),hash);
  report.offline={requestAttemptsOutsidePage:0,browserErrors:0};
  report.failures=results(issues);
  report.suggestions=results(suggestions);
  report.status=issues.size?'HOLD':'PASS';
  report.totalDisplayChecks=report.displays.reduce((s,d)=>s+d.assertions,0);
  if (!flag) {
    if (!fs.existsSync(saved)) fs.writeFileSync(saved,JSON.stringify(report,null,2)+'\n',{flag:'wx'});
    else {
      const former=JSON.parse(fs.readFileSync(saved,'utf8'));
      assert.deepEqual({...report,utc:former.utc},former,'Result changed, retaining the original receipt. Use --check for a read-only rerun.');
    }
  }
  console.log(JSON.stringify({sha256:pin,status:report.status,receipt:flag?null:path.basename(saved),
    checks:report.totalDisplayChecks,failures:report.failures,suggestions:report.suggestions},null,2));
  if(issues.size)process.exitCode=1;
}
main().catch(err=>{console.error(err);process.exitCode=2;});
