(()=>{
'use strict';
const $=id=>document.getElementById(id), put=(id,s)=>$(id).textContent=s;
const data=JSON.parse($('data').textContent), fmt=n=>n.toLocaleString('en-US');
const stamp=t=>new Date(t*1000).toISOString().slice(5,16).replace(/^(\d\d)-(\d\d)T/,'$2 Dec ');
const element=(tag,t,c)=>{const el=document.createElement(tag);if(t!==undefined)el.textContent=t;if(c)el.className=c;return el};
function count(v,n){return fmt(v)+' '+n+(v===1?'':'s')}
function list(id,items){
 $(id).replaceChildren(...items.map(([k,v])=>{const el=element('div');el.append(element('dt',k),element('dd',v));return el}));
}
function meter(key,title,q){
 const el=element('div',undefined,'meter'),line=element('div',undefined,'pair'),track=element('div',undefined,'track');
 const v=q[key],n=q.n;
 line.append(element('span',title),element('b',n?fmt(v)+' / '+fmt(n):'No reviews'));
 const fill=element('span');fill.style.width=(n?100*v/n:0)+'%';
 track.setAttribute('aria-hidden','true');track.append(fill);
 el.append(line,track);return el;
}
let now=data.rows.at(-1),market='pool';
const labels={unseen:'The affected pool did not appear in the recorded scans. We still need a fresh review of that market.',
 complete:'Pip read all six safety fields on every recorded return to the affected pool. The risk votes and prices show what happened next.',
 partial:'The reader recovered complete data for some reviews of the affected pool. Other checks still lacked fresh safety information.',
 incomplete:'The affected pool returned. Pip saw a report, but no recorded review had all six fresh safety fields.',
 missing:'The affected pool returned and its reviews still had no safety report. The cause needs another check.'};
function render(){
 const {pool,whole,h,end,complete,state,gap}=now,q=now[market];
 put('date',stamp(end)+' UTC');
 put('meaning',labels[state]+(complete?'':' Coverage has gaps.'));
 put('reading',stamp(data.start)+' – '+stamp(end)+' UTC');
 for(const [id,key] of [['observed','n'],['usable','fields'],['clear','both_risks'],['priced','price_pair']])put(id,(!pool.n&&key!=='n')?'—':fmt(pool[key]));
 for(const b of $('hours').children)b.setAttribute('aria-pressed',+b.value===h);
 for(const b of $('market').children)b.setAttribute('aria-pressed',b.value===market);
 put('scope',(market==='pool'?'Previously affected pool':'All markets')+' · '+count(q.n,'review')+' · '+count(q.cycles,'scan')+' with observations');
 $('meters').replaceChildren(...[['reported','Report present'],['fields','All six safety fields fresh'],['rug_yes','Rug Filter voted YES'],['both_risks','Both risk checks cleared'],['chart','Chart condition met'],['price_pair','Valid two-way price']].map(a=>meter(...a,q)));
 put('msg',!q.n?'No observations in this group. A missing review cannot count as a failure or a recovery.':
  count(q.missing,'missing report')+', '+fmt(q.present_but_old)+' outside the freshness limit and '+fmt(q.incomplete_fresh)+' fresh but incomplete. '+count(q.blocked,'review')+' skipped pricing after a safety check.');
 list('errors',[['Response exceeded the size limit',q.oversized],['Invalid-report notice recorded',q.invalid],['Risk Gate voted YES',q.macro_yes],['Two quotes recorded before validation',q.full]].map(([l,v])=>[l,q.n?fmt(v):'—']));
 const x=now.extra[market],r=x.table,active=x.bins.filter(n=>n>0).length;
 const forGroup=market==='pool'?'The affected pool':'At least one market';
 put('recurs',forGroup+' appeared in '+active+' of '+x.bins.length+' intervals of 15 minutes. Empty intervals show no recorded review of this group.');
 put('overlap',!q.n?'There are no completed reviews in this group.':fmt(x.together)+' of '+fmt(q.n)+' reviews had fresh, complete fields, both risk approvals and a valid two-way price at once. Of those, '+fmt(x.with_chart)+' also met the chart condition. These are preliminary checks.');
 list('fieldCounts',['Contract status','Mint authority','Freeze authority','Top ten holders','Largest holder','Liquidity lock'].map((label,i)=>[label,q.n?fmt(x.gaps[i]):'—']));
 list('ages',[['Fresh with six fields',r.fresh[6]],['Outside the time limit with six fields',r.late[6]],['Outside the time limit with gaps',q.present_but_old-r.late[6]],['No timestamp with six fields',r.absent[6]],['No timestamp with gaps',q.missing-r.absent[6]]].map(([label,n])=>[label,q.n?fmt(n):'—']));
 $('continuity').className=complete?'ok':'caution';
 put('continuity',complete?'The saved scan history met the coverage checks.':'Coverage is incomplete. Unseen reviews remain unknown.');
 list('coverage',[['All recorded scans',fmt(whole.cycles)],['Distinct tokens',fmt(whole.tokens)],['Reviews',fmt(whole.n)],['Scans with no reports',fmt(whole.all_missing)],['Longest interval between readings',fmt(gap)+' s']]);
 put('window','Coverage applies to all markets. Each window starts at 19:00 UTC. The longer windows contain the shorter ones.'+(now.matched?' At this check, the saved public inputs matched '+count(now.matched,'earlier checkpoint')+'.':''));
}
$('demo').hidden=!data.fixture;
for(const r of data.rows){
 const b=element('button',r.h+' hr');b.type='button';b.value=r.h;b.onclick=()=>{now=r;render()};$('hours').append(b);
}
for(const b of $('market').children)b.onclick=()=>{market=b.value;render()};
const s=data.install;
put('tests',fmt(s.tests)+' tests before installation');
put('version',fmt(s.installed_tests)+' focused tests passed on the installed files. Verified '+stamp(s.at_check)+' UTC with swaps off. The scanner was in watch-only mode.');
render();
})();