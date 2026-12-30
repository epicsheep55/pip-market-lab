// Synthetic evidence checks only. Standard JavaScript, no imports or data access.
// Quote money is integer micros. S and X are exact positive rational USDC/SOL.
// A cell's delta is the entire spendable reversal minus its own principal.
// Upper bounds have to be proved outside this classifier for every supported
// completion of that cell, with matching clocks, quantity, path and bank.
const L=420000n, H=723662n, CAP=820000n, D1=767350n, D2=1521825n;
const par=[6129n,100n];
const ceil=(a,b)=>(a+b-1n)/b;
const check=(v,m='malformed evidence')=>{ if(!v)throw Error(m); };
const mark=m=>check(Array.isArray(m)&&m.length===2&&m.every(x=>typeof x==='bigint'&&x>0n));
function band(D,S,X) {
  check([0n,D1,D2].includes(D));
  if(S==null) return null;
  mark(S); if(X!=null)mark(X);
  const [a,b]=S, [c,d]=X??[0n,1n];
  const open=CAP-ceil((D+50000n)*a,1000n*b);
  const U=open<H?open:H;
  const Q=1000n*b*d, C=(D+50000n)*a*d+50000n*c*b;
  return {U,Q,C,exactCost:X!=null};
}
function review(D,S,X,cells) {
  const b=band(D,S,X);
  if(!b)return {label:'entry mark missing'};
  const {U,Q,C,exactCost}=b;
  if(U<L)return {label:'cost band empty',count:0n};
  let next=L, excluded=0n, support=0n, observed=0n, receipt=0n;
  let strict=true, open=false, tie=false, positive=false;
  // Intervals must be ordered and disjoint. Gaps are always recorded as unknown.
  for(const {lo,hi,kind,upper,delta} of cells) {
    check(typeof lo==='bigint'&&typeof hi==='bigint'&&next<=lo&&lo<=hi&&hi<=U);
    if(lo>next)open=true;
    next=hi+1n;
    const n=hi-lo+1n;
    if(kind==='excluded'){
      check(upper==null&&delta==null); excluded+=n; continue;
    }
    check(kind==='supported'||kind==='unknown');
    if(kind==='supported')support+=n;
    if(upper!=null)check(typeof upper==='bigint');
    if(delta!=null){
      check(kind==='supported'&&lo===hi&&typeof delta==='bigint'&&delta>=-lo);
      check(upper==null||delta<=upper,'receipt contradicts claimed upper');
      receipt+=n;
      if(exactCost){
        observed+=n; tie ||= delta*Q===C; positive ||= delta*Q>C;
      }
    }
    const limit=delta??upper;
    if(limit==null){open=true;continue;}
    // With no exit mark, C/Q is an unattainable lower limit for positive X.
    if(limit*Q>C)open=true;
    if(limit*Q>C||(exactCost&&limit*Q===C))strict=false;
  }
  if(next<=U)open=true;
  const count=U-L+1n;
  const label=excluded===count?'all structurally excluded'
    :positive?'strict exception evidenced'
    :open?'strict gain unresolved'
    :!support?'gain excluded if supported, support unknown'
    :strict?'strict loss on supported amounts'
    :tie?'no strict gain, tie evidenced'
    :'no strict gain, tie unresolved';
  return {label,count,excluded,support,receipt,observed,
    supportUnknown:count-excluded-support,missingNet:count-excluded-observed};
}
// Analytic certificates concern hypothetical data, never a scan of an amount grid.
const capExcess=(a,b,u)=>{check(a>=0n&&b>0n&&u>=L);const p=a>=b?u:L;return a*p/b-p;};
const cpExcess=(R,W)=>{
  // Equal token reserves across independent constant-product states.
  // H(p)=Wp/(R+2p). If H'(L)<=1 its residual is decreasing throughout.
  const den=R+2n*L;
  check(R>0n&&W>0n);
  if(W*R>den*den)return null;
  return W*L/den-L;
};
let checks=0;
const same=(a,b)=>{check(a===b,'unexpected result: '+String(a)+' vs '+String(b));checks++;};
const fail=f=>{let rejected=false;try{f();}catch(e){rejected=true;}same(rejected,true);};
const blocked={lo:L,hi:H,kind:'excluded'};
const top=(upper,kind='supported')=>({lo:L,hi:H,kind,upper});
const row=(delta,upper)=>({lo:L,hi:L,kind:'supported',delta,upper});
const rest=upper=>({lo:L+1n,hi:H,kind:'unknown',upper});
const label=(cells,X=par,D=0n)=>review(D,par,X,cells).label;
const loss='strict loss on supported amounts', unsure='strict gain unresolved';
for(const [D,strict,clipped] of [[0n,6130n,H],[D1,53160n,H],[D2,99402n,723647n]]){
  const {C,Q,U}=band(D,par,par);
  same(U,H); same(C/Q+1n,strict);
  same(band(D,[613n,10n],par).U,clipped);
  same(label([top(strict-2n)],par,D),loss);
  same(label([top(strict-1n)],par,D),D===0n?'no strict gain, tie unresolved':loss);
  same(label([top(strict)],par,D),unsure);
  same(label([row(strict)],par,D),'strict exception evidenced');
}
same(review(0n,null,par,[]).label,'entry mark missing');
same(review(D2,[300n,1n],null,[]).label,'cost band empty');
same(review(D2,[400000000n,1571825n],null,[]).count,1n);
same(review(D2,[400000001n,1571825n],null,[]).count,0n);
same(label([blocked]),'all structurally excluded');
same(label([]),unsure);
same(label([top(6128n,'unknown')]),'gain excluded if supported, support unknown');
same(label([row(6128n),rest(6128n)]),loss);
same(label([row(6128n),rest(6129n)]),'no strict gain, tie unresolved');
same(label([row(6129n),rest(6128n)]),'no strict gain, tie evidenced');
same(label([row(6128n),rest(6130n)]),unsure);
same(label([row(6129n)]),unsure);
same(label([row(6129n),rest(6129n)],[6128999n,100000n]),'strict exception evidenced');
same(label([row(6129n),rest(6129n)],[6129001n,100000n]),loss);
same(label([top(3064n)],null),loss);
same(label([top(3065n)],null),unsure);
same(review(0n,[613n,10n],null,[top(3065n)]).label,loss);
const limited=review(0n,par,par,[row(6128n),rest(6128n)]);
same(limited.count,303663n); same(limited.observed,1n); same(limited.missingNet,303662n);
same(limited.supportUnknown,303662n);
fail(()=>label([row(6129n,6128n)]));
fail(()=>label([row(6128n),blocked]));
fail(()=>label([{...blocked,delta:0n}]));
fail(()=>label([row(-L-1n)]));
fail(()=>review(0n,[0n,1n],par,[]));
same(capExcess(1008n,1000n,H),5789n);
same(capExcess(100847n,100000n,H),6129n);
same(capExcess(1008475n,1000000n,H),6133n);
same(capExcess(729791n,723662n,H),6129n);
same(capExcess(999n,1000n,H),-420n);
same(cpExcess(7236620n,8000000n),-3985n);
same(cpExcess(7236620n,9000000n),48017n);
same(cpExcess(7236620n,10000000n),null);
const residual=p=>2n*(p/2n)+6130n-p;
same(residual(L+1n),6129n); same(residual(L+2n),6130n); same(residual(L+3n),6129n);
console.log(checks+' synthetic assertions passed, no market inputs.');
