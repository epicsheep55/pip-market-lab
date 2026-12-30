const find=id=>document.getElementById(id);
const show=(id,txt)=>{find(id).textContent=txt};
const usd=v=>Number(v).toLocaleString('en-US',{style:'currency',currency:'USD',minimumFractionDigits:2,maximumFractionDigits:2});
const mark=(v,pct=false)=>Number(v)===0?(pct?'0.00%':usd(0)):'−'+(pct?v+'%':usd(v));
const book=()=>snapshot.scenarios[document.querySelector('input[name="case"]:checked').value];
function shock(){
 const pct=find("drop").value, test=book().stress[pct];
 show('magnitude',pct+'%');
 find('drop').setAttribute('aria-valuetext',pct+' percent drop in both stocks');
 show('loss',mark(test.loss));show('left',usd(test.left));show('change',mark(test.decline,true));
 const extra=(Number(book().balances.combined.exact)-Number(snapshot.scenarios.A.balances.combined.exact))*Number(pct)/100;
 show('delta',Number(pct)===0?'No price change in this scenario.':extra>0?'This is '+usd(extra)+' more loss than SPY alone at the same decline.':'With SPY alone, both companies still affect the account.');
}
function draw(){
 const model=book(),q=model.balances, combined=q.combined;
 const nv=Number(q.NVDA.exact)/400, al=Number(combined.exact)/400;
 const chart=document.querySelector('.donut');
 chart.style.setProperty('--nv',nv+'%');
 chart.style.setProperty('--al',al+'%');
 chart.style.setProperty('--ot',(100-Number(q.cash.pct))+'%');
 show('percent',combined.pct+'%');show('total',usd(combined.usd));
 show('hidden',usd(model.indirect));show('direct',usd(model.combined_direct));
 show('nHidden',usd(model.nvidia_hidden));show('aHidden',usd(model.alphabet_hidden));
 show('oHidden',usd(q.other_SPY_net_assets.usd));
 for(const [letter,holding] of Object.entries({n:q.NVDA,a:q.Alphabet,o:q.other_SPY_net_assets,c:q.cash})){
   show(letter+'Total',usd(holding.usd));show(letter+'Pct',holding.pct+'%')
 }
 show('classes','Alphabet includes '+usd(q.GOOGL.usd)+' of GOOGL (Class A) and '+usd(q.GOOG.usd)+' of GOOG (Class C). Direct stock purchases use Class A.');
 show('status',usd(combined.usd)+' in both companies, or '+combined.pct+'% of the account. '+usd(model.indirect)+' through SPY and '+usd(model.combined_direct)+' directly.');
 shock();
}
document.querySelectorAll('input[name="case"]').forEach(el=>el.addEventListener('change',draw));
find('drop').addEventListener('input',shock);
window.addEventListener('pageshow',draw);draw();
