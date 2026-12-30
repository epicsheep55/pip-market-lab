(() => {
'use strict';
const by = id => document.getElementById(id);
const data = JSON.parse(by('snapshot').textContent);
const meta = new Map(data.sources.map(s => [s.source,s]));
const fmt = n=>n.toLocaleString('en-US');
const amount = n=>n == null ? '—' : String(n).replace(/^\d+/,s=>s.replace(/\B(?=(\d{3})+(?!\d))/g,','));
const when = value => value ? value.replace('T',' ').replace('Z',' UTC') : 'Time unknown';
const text = (id,value) => {by(id).textContent=value;};
const tag = (name,cls='',value) => {
  const n=document.createElement(name);
  if(cls)n.className=cls;
  if(value!==undefined)n.textContent=value;
  return n;
};
const bidi = (value,cls='')=>{
  const b=tag('bdi',cls,value??'Unknown');
  b.dir='auto';
  return b;
};
const known = {US:'United States',IL:'Israel',GB:'United Kingdom',JP:'Japan',CN:'China',HK:'Hong Kong'};
let names;
try{ names=new Intl.DisplayNames('en',{type:'region'}); }catch(e){ names=null; }
const country = code => {
  if(!code)return 'Unspecified';
  if(!Object.hasOwn(known,code))known[code]=names?.of(code)||code;
  return known[code];
};
const kindLabels=new Map([['common','Common stock'],['reit','REIT'],['adr','ADR'],['preferred','Preferred'],['fund','Fund'],['other','Other'],['unknown','Unspecified']]);
const values=new Map([['close','Close'],['delayed','Delayed'],['holding','Fund holding'],['reference','Reference'],['none','Listing only']]);
const identityOnly=r=>r.source.startsWith('openfigi');
const flagged=r=>identityOnly(r)&&r.timing==='Historical identifier · inactive evidence';
const unconfirmed=r=>identityOnly(r)||['RADA','AXU'].includes((r.symbol||'').toUpperCase());
const historical=r=>(r.price_source||r.source)==='sec_ftd';
const filings='sec_fsds_2026q3';
const common=r=>r.country==='US'&&r.source==='us_directory'&&r.kind==='common';
const under=r=>r.revenue_usd!==null&&r.revenue_usd.split('.')[0].length<9;
const annual=r=>amount(r.revenue_usd.replace(/(\.\d*?)0+$/,'$1').replace(/\.$/,''));
const comparable=r=>r.revenue_usd!==null;
const salesKey=s=>{
  if(!s)return '';
  const [whole,part='']=s.split('.');
  return whole.padStart(32,'0')+part.padEnd(32,'0');
};
const displayTiming=r=>historical(r)?'Estimated session'+(r.age===null?'':' · '+fmt(r.age)+' days earlier'):
     flagged(r)?r.timing:unconfirmed(r)?'Trading status unconfirmed':r.timing;
const sorter=new Intl.Collator('en',{numeric:true,sensitivity:'base'});
const cmp=(a,b)=>a===b?0:!a?1:!b?-1:sorter.compare(a,b);
const fold=s=>String(s||'').normalize('NFKD').toLowerCase().replace(/\p{M}+/gu,'').replace(/\s+/g,' ').trim();
const sizeOf = (n,x) => fmt(n)+' '+x+(n===1?'':'s');
const tally = (rows,key) => {
  const c=new Map();
  for (const r of rows)c.set(r[key],(c.get(r[key])||0)+1);
  return Array.from(c).sort((a,b)=>b[1]-a[1]||cmp(a[0],b[0]));
};
const rows=data.rows;
const missing='\u0001';
let region='all', page=1, filtered=[], sectors=[];
const counts=new Map([['all',rows.length],['US',0],['IL',0],['world',0],['unknown',0]]);
for(const [i,r] of rows.entries()){
  r.index=i;
  r.region=!r.country?'unknown':r.country==='US'||r.country==='IL'?r.country:'world';
  counts.set(r.region,counts.get(r.region)+1);
  r.market=country(r.country);
}
const words=r=> r.words??(r.words=fold([r.symbol,r.name,r.country,r.market,r.sector,r.kind,kindLabels.get(r.kind),r.venue,r.isin,r.issuer_id,r.source,r.price_source,r.revenue_source,r.sector_source].join(' ')));
const controls=['country','sector','source','price','kind','sales'];
if(meta.has(filings)){
  const eligible=rows.filter(common), measured=eligible.filter(comparable);
  const issuers=new Set(measured.map(r=>r.issuer_id)), below=new Set(measured.filter(under).map(r=>r.issuer_id));
  by('financials').hidden=false;
  text('salesHint','Annual sales are issuer revenue for the year ended June 30, 2026. They do not measure market value.');
  text('salesCoverage','Full file · '+sizeOf(issuers.size,'issuer')+' across '+fmt(measured.length)+' of '+fmt(eligible.length)+' US common listings. '+fmt(below.size)+' issuers under $100M. Sales unknown for '+sizeOf(eligible.length-measured.length,'listing')+'.');
  by('order').add(new Option('Sales low to high','sales'));
  by('order').add(new Option('Sales high to low','salesDesc'));
}
const choices=(id,label,items,display)=>{
  const root=by(id);
  root.replaceChildren(new Option(label,''));
  for(const item of items)root.add(new Option(display(item),item??missing));
};
const slugLabel=s=>s || 'Unknown source';
const allOf=(key,list=rows)=>Array.from(new Set(list.map(r=>r[key]))).sort(cmp);
const countryOptions=()=>{
  const codes=allOf('country',region==='all'?rows:rows.filter(r=>r.region===region));
  choices('country','All countries',codes.sort((a,b)=>cmp(country(a),country(b))),
          k=>k?country(k)+' · '+k:'Unknown market');
};
const sectorCounts=new Map(tally(rows,'sector'));
choices('sector','All sectors',allOf('sector'),k=>(k||'Unclassified')+' · '+fmt(sectorCounts.get(k)));
choices('source','All sources',Array.from(meta.keys()).sort(cmp),slugLabel);
choices('kind','All types',allOf('kind'),k=>kindLabels.get(k));
const regions=new Map([['all','All markets'],['US','United States'],['IL','Israel'],['world','Rest of world'],['unknown','Unknown market']]);
for(const [id,label] of regions){
  if(id==='unknown'&&!counts.get(id))continue;
  const button=tag('button','chip');button.type='button';button.dataset.region=id;
  button.append(tag('span','',label),tag('b','',fmt(counts.get(id))));
  button.addEventListener('click',()=>{if(region===id)return;region=id;countryOptions();apply();});
  by('regions').append(button);
}

function updateTotals(){
  const n=filtered.length;
  let market=0,other=0,close=0,holding=0,missingDates=0,conflicts=0,figi=0,estimates=0;
  const countries=new Set();
  for(const r of filtered){
    if(r.country)countries.add(r.country);
    if(r.conflict)conflicts++;
    if(identityOnly(r))figi++;
    if(historical(r)&&r.group==='other')estimates++;
    if(r.group==='market'){market++;if(r.price_kind==='close')close++;}
    else if(r.group==='other'){other++;if(r.price_kind==='holding')holding++;}
    else if(!r.asof)missingDates++;
  }
  const absent=n-market-other;
  text('total',fmt(n));text('market',fmt(market));text('other',fmt(other));text('unpriced',fmt(absent));
  text('breadth',fmt(countries.size)+(countries.size===1?' country':' countries')+' in view');
  text('split-market',fmt(close)+' close · '+fmt(market-close)+' delayed');
  text('split-other',fmt(holding)+' holding · '+fmt(other-holding)+' reference');
  text('missing',fmt(missingDates)+' with unknown dates');
  let offset=0;
  for(const [k,v] of [['market',market],['other',other],['unpriced',absent]]){
    const rect=by('m-'+k),length=n?1000*v/n:0;
    rect.setAttribute('x',String(offset));rect.setAttribute('width',String(length));offset+=length;
  }
  for(const b of by('regions').children)b.setAttribute('aria-pressed',String(region===b.dataset.region));
  const hints=[];
  if(figi)hints.push('OpenFIGI identifiers may be inactive. Current trading status is unconfirmed.');
  if(estimates)hints.push('SEC references are older estimates with inferred session dates.');
  if(region==='IL'||by('country').value==='IL')hints.push('ILS values are shekels per share or unit. 100 agorot = 1 ILS.');
  if(conflicts)hints.push(fmt(conflicts)+' records have conflicting values for the same symbol, venue, date, type and currency.');
  if(!market&&n)hints.push('No dated closing or delayed prices in this view.');
  if(!hints.length)hints.push('Values use the currency shown. Dates refer to source records. Select a symbol for details.');
  text('notice',hints.join(' '));
  const fragment=document.createDocumentFragment();
  sectors=tally(filtered,'sector');
  for(const [k,v] of sectors.slice(0,5)){
    const s=tag('span','sector');
    s.append(bidi(k||'Unclassified'),tag('strong','',fmt(v)));
    fragment.append(s);
  }
  if(sectors.length>5)fragment.append(tag('span','rest','+'+fmt(sectors.length-5)+' more'));
  if(!sectors.length)fragment.append(tag('span','rest','No records'));
  by('sectorCounts').replaceChildren(fragment);
}

function apply(){
  const query=fold(by('search').value).split(' ').filter(Boolean);
  const [country,sector,source,price,kind,sales]=controls.map(k=>by(k).value);
  filtered=rows.filter(r=> (region==='all'||r.region===region)
       && (!country||(r.country??missing)===country)
       && (!sector||(r.sector??missing)===sector)
       && (!source||r.source===source||r.price_source===source||r.sector_source===source||r.revenue_source===source)
       && (!sales||(sales==='under'&&under(r))||(sales==='measured'&&comparable(r))||(sales==='missing'&&common(r)&&!comparable(r)))
       && (price==='all'||r.group===price||r.price_kind===price)
       && (!kind||r.kind===kind)
       && (!query.length||query.every(s=>words(r).includes(s))));
  sortRows();
  updateTotals();
  page=1;
  draw();
}
function sortRows(){
  const key=by('order').value;
  filtered.sort((a,b)=>{
    let main;
    if(key==='date')main=(b.asof||'').localeCompare(a.asof||'');
    else if(key==='sales'||key==='salesDesc'){
      const x=salesKey(a.revenue_usd),y=salesKey(b.revenue_usd);
      main=x===y?0:!x?1:!y?-1:(x>y?1:-1)*(key==='sales'?1:-1);
    }
    else if(key==='country')main=cmp(a.market,b.market);
    else main=cmp(a[key],b[key]);
    return main||cmp(a.symbol,b.symbol)||cmp(a.venue,b.venue)||a.index-b.index;
  });
}
function small(s){return bidi(s,'small');}
function td(cls,...content){
  const cell=tag('td',cls);cell.setAttribute('role','cell');
  cell.append(...content);
  return cell;
}
function rowView(r){
  const tr=tag('tr');tr.setAttribute('role','row');
  const th=tag('th','identity');th.scope='row';th.setAttribute('role','rowheader');
  const b=tag('button','symbol');b.type='button';
  b.setAttribute('aria-haspopup','dialog');
  b.setAttribute('aria-label','Details for '+[r.symbol,r.name,r.venue,r.source].filter(Boolean).join(', '));
  b.append(bidi(r.symbol||'No symbol','ticker'),small(r.name||'Name unknown'));
  b.addEventListener('click',()=>detail(r));
  th.append(b);
  const value=td('quote numeric',bidi(amount(r.price),'number'),small(r.currency||'Currency unknown'));
  const basis=tag('span','badge '+r.group,values.get(r.price_kind));
  const hint=r.why||(historical(r)?'Older estimate':r.price_kind==='holding'?'Fund valuation':r.price_kind==='reference'?'Indicative only':'Market price');
  const evidence=td('evidence',basis,small(hint));
  if(r.conflict)evidence.append(tag('span','warning','Value conflict'));
  if(historical(r)&&unconfirmed(r))evidence.append(tag('span','warning','Trading status unconfirmed'));
  const age=r.age===null?'':r.age===0?'Snapshot date':r.age===1?'1 day earlier':fmt(r.age)+' days earlier';
  const date=td('record',bidi(r.asof||'Date unknown'),small(displayTiming(r)||age||'Unconfirmed date'));
  const instrument=td('type',bidi(r.sector||'Unclassified'),small(kindLabels.get(r.kind)));
  if(comparable(r))instrument.append(bidi('Annual sales $'+annual(r),'salesAmount'));
  const country=td('location',bidi(r.market),small([r.country,r.venue||'Venue unknown'].filter(Boolean).join(' · ')));
  const source=td('origin',bidi(r.source),small(r.price_source?'Value: '+r.price_source:'Source '+(meta.get(r.source)?.status||'unknown')));
  tr.append(th,country,instrument,value,evidence,date,source);
  return tr;
}
function draw(){
  const size=Number(by('size').value),n=filtered.length,pages=Math.ceil(n/size);
  page=Math.max(1,Math.min(page,pages||1));
  const start=(page-1)*size,stop=Math.min(n,start+size);
  const fragment=document.createDocumentFragment();
  for(const r of filtered.slice(start,stop))fragment.append(rowView(r));
  by('body').replaceChildren(fragment);
  text('range',n?fmt(start+1)+'–'+fmt(stop)+' of '+sizeOf(n,'listing'):'0 matching listings');
  by('empty').hidden=n!==0;
  if(!n){
    text('emptyTitle',rows.length?'No matching listings':'No listing data in this snapshot');
    text('emptyText',rows.length?'Change a filter or try a shorter search.':'See the source notes for coverage and availability.');
    by('emptyReset').hidden=!rows.length;
  }
  by('page').value=String(page);by('page').max=String(pages||1);by('page').disabled=pages<=1;
  by('prev').disabled=page<=1;by('next').disabled=page>=pages;
  text('pages','of '+fmt(pages||1));
}

function field(list,label,value){
  const dt=tag('dt','',label),dd=tag('dd');
  dd.append(bidi(value??'Unknown'));list.append(dt,dd);
}
function detail(r){
  const s=meta.get(r.source);
  text('detailTitle',r.symbol||r.name||'Listing details');
  const body=by('detailBody');
  const name=tag('p','company');name.append(bidi(r.name||'Name unknown'));
  const dl=tag('dl');
  const currency=r.currency||'Currency unknown';
  field(dl,'Venue',[r.market,r.country,r.venue||'Venue unknown'].filter(Boolean).join(' · '));
  field(dl,'Instrument',kindLabels.get(r.kind));
  field(dl,'Sector',r.sector||'Unclassified');
  if(r.sector_source)field(dl,'Sector source',r.sector_source+(r.kind==='unknown'?' · issuer only':''));
  field(dl,'ISIN',r.isin);
  field(dl,'Issuer ID',r.issuer_id);
  if(comparable(r)){
    field(dl,'Annual issuer sales',annual(r)+' USD');
    field(dl,'Fiscal year ended',r.revenue_period);
    field(dl,'Revenue source',r.revenue_source+' · one amount per issuer, shared across share classes');
  }else if(common(r)&&meta.has(filings))field(dl,'Annual issuer sales','Unknown for the year ended June 30, 2026');
  field(dl,'Reported type',values.get(r.price_kind));
  field(dl,'Value per share or unit',r.price?amount(r.price)+' '+currency:r.why);
  field(dl,'Record date',r.asof||'Date unknown');
  if(r.age!==null)field(dl,'Date gap',sizeOf(r.age,'day')+' before the UTC snapshot date');
  if(historical(r))field(dl,'Session','Older SEC reference. Session date estimated from settlement. USD is inferred.');
  if(r.timing&&(flagged(r)||!unconfirmed(r)))field(dl,'Timing note',r.timing);
  if(unconfirmed(r))field(dl,'Listing status',flagged(r)?'Evidence of inactivity. No current trading status confirmed.':'Trading status unconfirmed. An identifier may be inactive.');
  field(dl,'Previous close',r.prior?amount(r.prior)+' '+currency+' · '+r.prior_asof:'No comparable dated close');
  field(dl,'Shares / units traded',r.volume===null?'Unknown':amount(r.volume));
  field(dl,'Listing source',r.source);
  field(dl,'Retrieved',when(s.retrieved_utc));
  if(r.price_source){
    const other=meta.get(r.price_source);
    field(dl,'Value source',r.price_source);
    field(dl,'Value source retrieved',when(other.retrieved_utc));
    field(dl,'Value limitations',other.limitations.join(' · ')||'No limitations supplied');
  }
  body.replaceChildren(name,dl);
  if(r.conflict)body.append(tag('p','warning','Conflicting same-day values. All supplied records remain separate.'));
  if(r.currency==='ILS')body.append(tag('p','fine','ILS amounts are in shekels per share or unit. 100 agorot equal one shekel.'));
  if(r.source==='twse'&&r.currency==='TWD')body.append(tag('p','fine','TWD is inferred for this instrument class.'));
  if(r.price_kind==='holding')body.append(tag('p','fine','A holding value may be in the reporting fund’s currency.'));
  body.append(tag('p','fine',s.scope||'No source scope supplied.'));
  for(const limit of s.limitations)body.append(tag('p','fine',limit));
  by('details').showModal();
  by('details').scrollTop=0;
}
function sources(){
  const bySource=new Map();
  for(const s of data.sources)bySource.set(s.source,{n:0,attached:0,market:0,other:0,min:null,max:null});
  for(const r of rows){
    bySource.get(r.source).n++;
    const t=bySource.get(r.price_source||r.source);
    if(r.price_source)t.attached++;
    if(r.group!=='unpriced')t[r.group]++;
    if(r.group==='market'){
      if(!t.min||r.asof<t.min)t.min=r.asof;
      if(!t.max||r.asof>t.max)t.max=r.asof;
    }
  }
  const list=by('sourceList');
  if(!meta.size)list.append(tag('p','fine','No source receipts supplied.'));
  for(const s of data.sources){
    const counts=bySource.get(s.source);
    const block=tag('article','sourcebox');
    const h=tag('h3');
    h.append(bidi(s.source),tag('small','source-status '+(s.status==='ok'?'ok':'limited'),s.status));
    const marks=counts.market?(counts.min===counts.max?counts.min:counts.min+' to '+counts.max):'None';
    const scope=s.source===filings?fmt(rows.filter(r=>r.sector_source===filings).length)+' sector links · '+fmt(rows.filter(comparable).length)+' annual sales links':
                counts.attached?fmt(counts.attached)+' records linked to existing listings':fmt(counts.n)+' listing records';
    const p=tag('p','sourcetotals',scope+' · '+fmt(counts.market)+' market prices · '+fmt(counts.other)+' other dated values');
    const summary=tag('p','source-limit',s.limitations[0]||s.scope||'No scope or limitations supplied.');
    block.append(h,p,summary);
    if(s.source.startsWith('openfigi'))block.append(tag('p','warning','Inventory only. Identifiers may be inactive. Trading status is unconfirmed.'));
    if(s.source==='sec_ftd')block.append(tag('p','warning','Older reference estimates. Session dates and USD units are inferred. These are not current exchange closes.'));
    if(s.source==='twse')block.append(tag('p','warning','TWD inferred for documented instrument classes only. Missing currency leaves the value unavailable.'));
    if(s.source===filings)block.append(tag('p','warning','A sector can describe the issuer while the instrument type remains unknown. Sales cover only a subset of US common stocks.'));
    else if(s.rows!==null&&s.rows!==counts.n+counts.attached)block.append(tag('p','warning',fmt(s.rows)+' original rows reported. The count in this file differs.'));
    const more=tag('details'),dl=tag('dl');
    more.append(tag('summary','','Dates, units and source notes'));
    field(dl,'Coverage',s.scope);
    field(dl,'Market price dates',marks);
    field(dl,'Source date',s.asof);
    field(dl,'Retrieved',when(s.retrieved_utc));
    field(dl,'Units',s.units.join(' · ')||'Unknown');
    field(dl,'Limitations',s.limitations.join(' · ')||'No limitations supplied');
    field(dl,'Usage terms',s.terms.join(' · ')||'Not supplied');
    for(const url of s.sources)field(dl,'Public source',url);
    more.append(dl);block.append(more);list.append(block);
  }
  const limited=data.sources.filter(s=>s.status!=='ok').length;
  text('sourceHint',sizeOf(data.sources.length,'source')+(limited?' · '+fmt(limited)+' limited':'')+' ↓');
}
let timer;
function reset(){
  clearTimeout(timer);region='all';countryOptions();
  for(const k of controls)by(k).selectedIndex=0;
  by('search').value='';by('order').selectedIndex=0;
  apply();
}
function go(n){
  if(Number.isSafeInteger(n)&&n>=1)page=n;
  draw();
  if(filtered.length){
    by('grid').scrollIntoView({block:'start'});
    by('body').querySelector('button')?.focus({preventScroll:true});
  }
}
for(const id of controls)by(id).addEventListener('change',apply);
by('order').addEventListener('change',()=>{sortRows();page=1;draw();});
by('size').addEventListener('change',()=>{page=1;draw();});
by('search').addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(apply,95);});
by('search').addEventListener('keydown',e=>{if(e.key==='Enter'){clearTimeout(timer);apply();}});
by('clear').addEventListener('click',reset);
by('emptyReset').addEventListener('click',()=>{reset();by('search').focus();});
by('prev').addEventListener('click',()=>go(page-1));
by('next').addEventListener('click',()=>go(page+1));
by('page').addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();go(by('page').valueAsNumber);}});
by('page').addEventListener('change',()=>{const n=by('page').valueAsNumber;if(Number.isSafeInteger(n)&&n>0)page=n;draw();});
by('close').addEventListener('click',()=>by('details').close());
document.addEventListener('keydown',e=>{
  if(e.key==='/'&&!e.ctrlKey&&e.altKey&&!e.metaKey&&!by('details').open&&!e.target.matches('input,select,textarea')){
    e.preventDefault();by('search').focus();
  }
});
countryOptions();sources();apply();
for(const id of ['interactive','skip','nav'])by(id).hidden=false;
})();
