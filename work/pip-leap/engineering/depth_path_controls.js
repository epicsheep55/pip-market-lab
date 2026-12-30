"use strict";
// Synthetic-only inverse interval cross-check using BigInt. No data or I/O.
// Each target range is pulled back across a four-leg unchanged-state path.
// The forward oracle uses a direct ceiling, separate from the inverse steps.
function checkPathIntervals(){
const Q=1n<<64n,MAX=Q-1n,M=1000000n,N=100000000n;
const up=(a,b)=>(a+b-1n)/b;
const small=(a,b)=>a<b?a:b,large=(a,b)=>a>b?a:b;
function forward(P,g) {
 if(g==null||g<1n||g>MAX)return null;
 const {L,S,f,v,d,a,b}=P;
 const n=g*(M-f)/M;
 if(n===0n||S<=a+up(a,N)||S>=b-up(b,N))return null;
 const e=d?up(L*Q*S,L*Q+n*S):S+n*Q/L;
 if(e<=a+up(a,N)||e>=b-up(b,N))return null;
 const o=d?L*(S-e)/Q:L*Q*(e-S)/(S*e);
 return o>0n&&o<=v?o:null;
}
function backwards(P,limit) {
 if(!limit)return null;
 const {L,S,f,v,d,a,b}=P;
 const y=limit[0], V=small(v,limit[1]);
 const lo=a+up(a,N)+1n,hi=b-up(b,N)-1n;
 if(y<1n||V<y||S<lo||S>hi)return null;
 const maxDelta=d?S-lo:hi-S;
 const atLeast=y=>d?up(y*Q,L):y*S>=L*Q?maxDelta+1n:up(y*S*S,L*Q-y*S);
 const minK=atLeast(y),maxK=small(maxDelta,atLeast(V+1n)-1n);
 if(minK>maxK)return null;
 const gFor=k=>d&&k>=S?MAX+1n:up(M*(d?up(k*L*Q,S*(S-k)):up(k*L,Q)),M-f);
 const lower=gFor(minK),upper=small(MAX,gFor(maxK+1n)-1n);
 return lower<=upper?[lower,upper]:null;
}

const check=(p,msg)=>{if(!p)throw Error(msg)};
const pools=[];
for(const S of [Q/2n,Q,2n*Q,Q+Q/1000000n])
for(const L of [10n**8n,10n**14n,Q,3n*Q/2n])
for(const f of [0n,1n,2500n,3000n,999999n])
for(const d of [true,false]){
  pools.push({S,L,f,d,a:S-S/500n,b:S+S/500n,v:MAX});
}
let paths=0, supported=0, tests=0, returned=0;
for(let i=0;i<pools.length;i++)for(const dir of [1,3,19]){
 const X=pools[i],Y=pools[(i*47+dir)%pools.length];
 const reverseX={...X,d:!X.d},reverseY={...Y,d:!Y.d};
 for(const clamp of [500n,723660n,MAX])for(const target of [1n,100n,723661n,723662n]){
  const path=[{...X,v:clamp},Y,reverseY,reverseX];
  const I=path.reduceRight((interval,p)=>backwards(p,interval),[target,MAX]);
  paths++; if(I)supported++;
  const checkAmt=(g)=>{
    const y=path.reduce((a,p)=>forward(p,a),g);
    const valid=y!==null&&y>=target;
    const oracle=I!==null&&g>=I[0]&&g<=I[1];
    check(valid===oracle,"inverse/forward");
    if(y!==null){check(y<g,"unchanged strict bound");returned++}
    tests++;
  }
  for(const g of [1n,2n,500n,723661n,723662n,723663n,MAX])checkAmt(g);
  if(I)for(const g of [I[0]-1n,I[0],(I[0]+I[1])/2n,I[1],I[1]+1n])checkAmt(g);
  if(I&&target===723662n)check(723662n<I[0],"full principal impossible");
 }
}
return {paths,supported,tests,returned};
}
if(typeof module!=="undefined")module.exports=checkPathIntervals;
