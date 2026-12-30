const shortNames={Separate:'Separate exits',Joint:'Group exit',Fixed:'Timer',Hold:'Hold majors',SOL:'Hold SOL',Cash:'Stay in cash'};
const shortActive=['Separate','Joint','Fixed'];
function clockTime(m){
 return String(20+Math.floor(m/60)).padStart(2,'0')+':'+String(m%60).padStart(2,'0');
}
function roundOne(){
 const g=D.rounds.cases[s.shortCost],n=s.period,d=g.decisions[n],ok=Object.values(d.move).filter(v=>v>0).length;
 for(const [i,b]of [...$('times').children].entries()){
  const r=g.decisions[i];
  b.setAttribute('aria-pressed',String(i===s.period));
  b.innerHTML='<strong>'+r.utc+'</strong><span>'+(r.opened.Separate?unit(r.opened.Separate,'buy'):'No buys')+'</span><span class="'+ink(r.net.Separate)+'">'+delta(r.net.Separate)+'</span>';
 }
 const foot=d.selected.length?d.selected.join(' · '):'No selection';
 $('detailTime').textContent=d.utc+' UTC · '+foot;
 $('moveSummary').textContent=ok+' of 12 could cover '+(ok===1?'its':'their')+' costs with ideal timing. These amounts are upper bounds per 62¢, including the coins we skipped.';
 $('bounds').innerHTML=Object.keys(d.move).sort().map(k=>'<div class="cell'+(d.move[k]>0?' pos':'')+'">'+k+'<span>'+delta(d.move[k])+'</span></div>').join('');
 const items=shortActive.map(z=>[shortNames[z],d.opened[z],tone(d.net[z],delta(d.net[z]))]);
 $('methods').innerHTML=grid(['Rule','Buys','After costs'],items);
 $('votesShort').textContent=d.positive+' of 12 coins rose in the preceding 20 minutes. '+(d.selected.length?'The first three qualified in this price test.':'It took six rising coins to enter.');
 const names=d.selected;
 const table=$('saleTimes');
 if(!names.length)table.innerHTML='';
 else{
   const entries=names.map(k=>[k,...shortActive.map(key=>{
     const r=d.exits[key][k];
     if(!r)return 'Skipped';
     return clockTime((n+1)*20+r[0])+'<small>'+({'profit signal':'Gain signal','scheduled':'Timer','gap':'Gap','stop':'Stop'})[r[1]]+'</small>';
   })]);
   table.innerHTML='<p class="label">Sale times · UTC</p>'+grid(['Coin','Separate','Group','Timer'],entries,'four');
 }
 $('announce').textContent=d.utc+' UTC, '+foot+', '+rates[s.shortCost]+'. Separate exits '+delta(d.net.Separate)+'. '+ok+' out of twelve positive upper bounds.';
}
function grid(headings,rows,style=''){
 function row(items,top){return '<div class="choiceLine '+style+(top?' head':'')+'" role="row">'+items.map((q,i)=>'<span role="'+(top?'columnheader':i?'cell':'rowheader')+'">'+q+'</span>').join('')+'</div>'}
 return '<div class="board" role="table" aria-label="'+headings.join(', ')+'">'+row(headings,true)+rows.map(x=>row(x,false)).join('')+'</div>';
}
function drawRounds(){
 const g=D.rounds.cases[s.shortCost],m=g.controls,q=m.Separate;
 const same=g.decisions.every(d=>shortActive.slice(1).every(k=>JSON.stringify(d.exits[k])===JSON.stringify(d.exits.Separate)));
 const why=q.sales===0?'No entries qualified.':same?'All three rules made identical sales.':'At least one exit or entry differed across the rules.';
 $('roundIntro').innerHTML='<p class="caution">Reference prices only. The twelve ranked coins had minimum purchases above 62¢. Costs are '+rates[s.shortCost]+', excluding setup.</p><div class="metrics">'+
  card('Separate exits',usd(q.final,4),unit(q.sales,'sale')+' · '+delta(q.net)+' versus cash. '+why)+
  card('Positive upper bounds',g.positive+' / 72','Even with ideal timing, '+g.windows+' of 6 windows had any coin able to clear costs.')+
  card('Best possible net move',delta(g.maximum),'The highest upper bound on one 62¢ purchase. No claim this price was available.')+'</div>';
 $('outcomes').innerHTML=grid(['Approach','Sales','Ending cash'],Object.entries(shortNames).map(([k,v])=>[v,m[k]?m[k].sales:'—',m[k]?tone(m[k].net,usd(m[k].final,4)):'Unknown']));
 $('netNote').textContent=unit(q.wins,'win')+' on '+unit(q.sales,'sale')+'. Separate exits moved '+delta(q.gross)+' before '+cents(q.fees,4)+' in costs.'+(q.sales?' Removing the best sale leaves '+usd(CASH+q.less_top,4)+'.':'');
 roundOne();
}
function initReleased(){
 $('roundContent').innerHTML='<div class="work"><div class="box">'+
 '<div class="row"><h3>Net change by decision</h3><p class="label">Separate exits · UTC</p></div>'+
 '<div id="times" class="gridtime block" role="group" aria-label="Decision times"></div>'+
 '<h3 id="detailTime"></h3><p class="muted branch" id="votesShort"></p>'+
 '<div id="methods" class="block"></div><div id="saleTimes"></div></div>'+
 '<div class="box slip"><h3>One $8 account per rule</h3><div class="block" id="outcomes"></div><p class="muted" id="netNote"></p></div></div>'+
 '<div class="box block"><h3>What if we could see the future?</h3><p class="muted branch" id="moveSummary"></p><div class="matrix" id="bounds"></div></div>';
 choose('shortCost',[['low','Low'],['standard','Standard'],['stress','Higher']],drawRounds);
 for(let i=0;i<6;i++){
   const b=document.createElement('button');b.className='period';b.dataset.v=String(i);
   b.addEventListener('click',()=>{s.period=i;roundOne()});$('times').appendChild(b);
 }
 drawRounds();
}
