'use strict';
// Invert only the two one-sided tails needed for the 5,000-per-arm counterexample.
// Sum probability ratios from the boundary count into the rarer tail.
const {assert,path,fs,digest}=require('../profit_review/browser.cjs');
const n=5000;
function boundary(x,upper){
 let lc=0;for(let i=1;i<=x;i++)lc+=Math.log((n+1-i)/i);
 let l=upper?x/n:0,h=upper?1:x/n;
 for(let i=0;i<58;i++){
  const p=(l+h)/2;
  let term=Math.exp(lc+x*Math.log(p)+(n-x)*Math.log1p(-p)),sum=term;
  if(upper){
   for(let j=x;j>0&&term>1e-24;j--){term*=j*(1-p)/((n-j+1)*p);sum+=term}
  }else{
   for(let j=x;j<n&&term>1e-24;j++){term*=(n-j)*p/((j+1)*(1-p));sum+=term}
  }
  if(upper?sum>.025:sum<.025)l=p;else h=p;
 }
 return (l+h)/2;
}
const control=boundary(500,true);
const vendor=x=>Math.max(0,n*(boundary(x,false)-control)*60-100)*.30*.96;
const at650=vendor(650),at649=vendor(649),work=52*40;
const cents=x=>Math.round(x*100)/100;
const results={task:'PIP-276',sha256:digest(__filename),controlUpper:control,contributionAfterCollection:{at650,at649},
 shortfallCases:Array.from({length:7},(_,i)=>({clientsWith649:i,clientsWith650:6-i,afterLabor:cents((6-i)*at650+i*at649-work)})),
 oneUnpaid:cents(5*at650-work),minutesUntilMarginGone:(6*at650-work-4000)*60/40,
 strictCountThreshold:6*at649-work<4000&&6*at650-work>=4000?150:null};
assert.equal(results.shortfallCases[0].afterLabor,4043.63);assert.equal(results.shortfallCases[6].afterLabor,3943.18);
assert.equal(results.oneUnpaid,3023.03);assert.equal(results.strictCountThreshold,150);
const reference=path.join(__dirname,'../pilot_math/Reference.json');
assert.equal(digest(reference),'04a312a690be51da457925498da84bf0f08e0416a728e5282bf497abbb0c55ee');
const match=JSON.parse(fs.readFileSync(reference,'utf8')).rows.find(r=>r.starts===2&&r.paying===6&&r.n===n&&r.treatment_pct===13);
assert(Math.abs(match.lower_collected-at650)<1e-6&&match.extra_required_lower===results.strictCountThreshold);
results.utc=new Date().toISOString();
console.log(results);
if(process.argv.includes('--record'))fs.writeFileSync(path.join(__dirname,'Threshold.json'),JSON.stringify(results,null,2)+'\n',{flag:'wx'});
