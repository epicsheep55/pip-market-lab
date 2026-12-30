'use strict';
const $=x=>document.getElementById(x);
const s={poolTime:'00:10',setup:'reuse',cut:'75',exitRule:'separate',years:'later',longCost:'standard',remove:'full',strategy:'Absolute',shortCost:'standard',period:0};
const CASH=8000000;
const sign=x=>x>0?'+':x<0?'−':'';
const ink=x=>x==null?'warn':x>0?'gain':x<0?'loss':'flat';
function decimal(x,p){return (Math.round(Math.abs(x)/(10**(6-p)))/10**p).toFixed(p)}
const usd=(x,p=2)=>x==null?'Unknown':(x<0?'−':'')+'$'+decimal(x,p);
const cents=(x,p=2)=>x==null?'Unknown':(x<0?'−':'')+decimal(x*100,p)+'¢';
const plus=(x,p=2)=>x==null?'Unknown':sign(x)+usd(Math.abs(x),p);
const delta=x=>x==null?'Unknown':sign(x)+cents(Math.abs(x),4);
const tone=(num,t)=>'<span class="'+ink(num)+'">'+t+'</span>';
const unit=(num,noun)=>num+' '+noun+(num===1?'':'s');
const dl=rows=>'<dl class="ledger">'+rows.map(([a,b])=>'<div><dt>'+a+'</dt><dd>'+b+'</dd></div>').join('')+'</dl>';
function card(title,value,note,flag=''){
 return '<article class="tile'+(flag?' first':'')+'"><div class="label">'+title+(flag?'<span class="tag">'+flag+'</span>':'')+'</div><p class="big">'+value+'</p><p>'+note+'</p></article>';
}
function choose(id,choices,render){
 let box=$(id);
 for(const [val,label] of choices){
  const b=document.createElement('button');
  b.setAttribute('aria-pressed',String(val===s[id]));
  b.textContent=label;b.dataset.v=val;
  b.addEventListener('click',()=>{
    if(s[id]===val)return;
    s[id]=val;
    for(const a of box.querySelectorAll('button'))a.setAttribute('aria-pressed',String(a===b));
    render();
  });box.appendChild(b);
 }
}
function lane(r){
 const missing=r.status!=='sold',when=missing?r.missing_at:r.due;
 const pos=j=>100*j/15+'%';
 const kind=missing?'warn':ink(r.change);
 const reason=({deadline:'Timer',profit:'Profit signal',stop:'Stop signal'})[r.reason]||'No reading';
 const words=r.signal==null?reason:reason+' '+r.signal;
 const ending=when==null?'No entry':(missing?'Gap ':'Sale ')+when;
 const mark=(j,cl)=>j==null?'':'<i class="marker '+cl+'" style="left:'+pos(j)+'"></i>';
 const axis='<span class="track '+kind+'" aria-hidden="true"><i class="run '+(missing?'dash':'')+'" style="width:'+pos(when||0)+'"></i>'+mark(r.signal,'ring')+mark(when,missing?'gap':'')+'</span>';
 return '<div class="lane"><div><strong>Pick '+r.rank+'</strong><small>'+words+'</small></div>'+axis+'<div class="right"><strong class="'+kind+'">'+delta(r.change)+'</strong><small>'+ending+'</small></div></div>';
}
function renderPool(){
 const p=D.pool.find(a=>a.clock===s.poolTime),c=p.cases[s.cut],v=c[s.setup][s.exitRule],isSeparate=s.exitRule==='separate';
 const other=c[s.setup][isSeparate?'clock':'separate'],best=Math.max(...c.instant);
 const priced=v.terminal!=null,active=s.setup==='reuse',gapCount=v.unresolved;
 $('gates').innerHTML=card('Simulation after checks','$8.00','0 of 3 buys admitted. Even 40¢ plus the initial reserve needed '+cents(p.admission.minimum_required,4)+'.','Blocked')+
 card('First purchase with setup',cents(p.october,4),'A 62¢ purchase plus two October deposits and fees exceeded the 80¢ limit.')+
 card('Best immediate sale',cents(best,4),'Required 58.90¢ back after network fees. All three missed, even with existing accounts.');
 $('saleTitle').textContent=isSeparate?'Sell each pick on its own signal':'Hold to minute 15 or stop';
 $('lines').innerHTML='<div class="axis" aria-hidden="true"><span></span><span class="marks"><span>0</span><span>5</span><span>10</span><span>15</span></span></div>'+v.trades.map(lane).join('');
 $('timing').textContent='Numbers mark minutes after entry. '+(isSeparate?'A profit or stop signal requests a sale two one-minute windows later (61–179 seconds).':'Only a stop signal can bring the sale forward.')+' '+(active?'Assumes the four token accounts already exist.':'December deposits count against cash. A deposit can trigger an earlier stop.');
 const warning=v.trades.some(x=>x.recovered!=null&&x.recovered<0)?' A sale fee exceeded its proceeds.':'';
 const caution=priced?(active?'Opening checks still failed. No deposits were charged in this example.':'Includes deposits at December rates with no refund.'):'No final balance. '+unit(gapCount,'position')+(gapCount===1?' lacks':' lack')+' a required price. Cash on hand of '+usd(v.cash,4)+' excludes those holdings.';
 $('settlement').innerHTML='<p class="meta warn">Hypothetical ending cash</p><p class="big">'+usd(v.terminal,4)+'</p><p class="note">'+(priced?tone(v.change,delta(v.change))+' versus cash · ':'')+unit(v.wins,'win')+' in '+unit(v.closed,'sale')+'</p>'+
 dl([['Paid, incl. setup',usd(v.paid,4)],['Deposits within that',usd(v.locked,4)],['Recovered after fees',usd(v.recovered,4)],[isSeparate?'Timer alternative':'Separate exits',usd(other.terminal,4)]])+
 '<p class="muted">'+caution+warning+'</p>';
 $('announce').textContent='Entry '+s.poolTime+' UTC was blocked. Hypothetical ending cash '+usd(v.terminal,4)+'. '+caution+warning;
}
function layoutConverter(){
 $('converter').innerHTML='<p>The original six picks had a 0.75% assumed cost each time money changed between USDC and SOL. Move the slider to change that one assumption for both conversions. Only the 00:10 and 23:20 samples appear here. They stay fixed when you switch the entry window above.</p>'+
 '<div class="slider"><label for="price">Conversion cost each way</label><output id="readout" for="price"></output><input type="range" id="price" min="0" max="75" value="75" step="1" aria-describedby="ratioText"><div class="ticks"><span>0%</span><span>0.75%</span></div></div>'+
 '<div class="switch" id="reserveMode" role="group" aria-label="Pool reserves"></div><p class="read" id="ratioText"></p><div class="matrix" id="revGrid"></div>'+
 '<p>These estimates use the first opening and late samples. The 58.90¢ floor still permits losing 3.10¢. Even at 0% conversion cost the best return is below 62¢. Other limits can independently block a purchase.</p>'+
 '<p>At 0.48% both reserve treatments clear the exact 95% test for all six. A separate rounded screen asks for 59.96¢ before the two fees. To pass both versions of that screen on all six, the modeled cost must fall to 0.46% or less. No route offering this price is established.</p>';
 s.reserveMode='post_buy';
 choose('reserveMode',[['post_buy','After purchase'],['unchanged','Unchanged pool']],updateSlider);
 $('price').addEventListener('input',updateSlider);
 updateSlider();
}
function updateSlider(){
 const k=Number($('price').value),pct=(k/100).toFixed(2)+'%',a=D.conversions[s.reserveMode];
 $('readout').value=pct;$('price').setAttribute('aria-valuetext',pct+' per conversion');
 const n=a.filter(x=>x.returns[k]>=589000).length;
 $('ratioText').textContent=n+' of 6 reach the immediate resale floor of 58.90¢ after fees.';
 $('revGrid').innerHTML=a.map(x=>'<div class="cell'+(x.returns[k]>=589000?' pos':'')+'">'+x.clock+' · '+x.rank+'<span>'+cents(x.returns[k],4)+'</span><span>'+(x.returns[k]>=589000?'Meets':'Below')+'</span></div>').join('');
}
function initPool(){
 choose('poolTime',D.pool.map(p=>[p.clock,p.clock]),renderPool);
 choose('setup',[['reuse','Reuse'],['new','New']],renderPool);
 choose('cut',[['75','0.75%'],['150','1.50%']],renderPool);
 choose('exitRule',[['separate','Separate'],['clock','Timer']],renderPool);
 renderPool();layoutConverter();
}
