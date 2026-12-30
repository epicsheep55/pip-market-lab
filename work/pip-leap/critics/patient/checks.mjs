import { regimeTest,panelTest,resetSigns,missedEntries,reserveExample,jointStress } from './bounds.mjs';

function requireCheck(value,label) { if (!value) throw new Error(label); }
const example=reserveExample();
requireCheck(example.sizeMicroUSD===771731n && example.purchasedLamports===12836458n && example.saleMicroUSD===781457n,'fixed-point sizing');
requireCheck(example.activeProfitPicoUSD===-2274000000n && example.transactionProfitPicoUSD===3676000000n,'opposite fee marks');
requireCheck(example.untouchedWealthPicoUSD===8880000000000n && example.terminalWealthPicoUSD===8877726000000n,'reserve baseline');
const even=Array(59).fill(1);
const losses=Array(59).fill(-1);
const plain=regimeTest(even);
requireCheck(plain.intact===59n && plain.one.retained===47n && plain.two.retained===35n && plain.twoPlusOneMonth.retained===34n,'disjoint windows');
requireCheck(regimeTest(losses).twoPlusOneMonth.retained===-59n,'never forced to discard losses');
const single=Array(59).fill(0), other=Array(59).fill(0);
single[1]=100;
other[30]=90;
const p=panelTest([single,even,other,losses]);
requireCheck(p.winner===0 && p.originalWinnerWorst===0n && p.bestFixedInHindsight===47n && p.reselectedInHindsight===90n,'selection ordering');
const accounts=[12,12,12,12,11].map(n=>Array(n).fill(0));
for(let i=0;i<5;i++) accounts[i][i===0?11:i===1?0:5]=1;
const w=resetSigns(accounts);
requireCheck(w.positive===5 && w.worstPositive===3,'rolling deletion can affect two accounts');
for(let test=0;test<32;test++) {
  const g=Array.from({length:9},(_,i)=>(i*7+test*3)%23-9);
  const h=g.map((_,i)=>(test+i)%4);
  const total=g.reduce((u,v)=>u+v,4);
  const result=missedEntries(total,g,h);
  const exact=Array(10).fill(total);
  for(let mask=0;mask<512;mask++) {
    let count=0, remaining=total;
    for(let i=0;i<9;i++) if((1<<i)&mask) {count++;remaining-=g[i]+h[i];}
    for(let k=count;k<=9;k++) exact[k]=Math.min(exact[k],remaining);
  }
  requireCheck(result.worstByMissCount.every((v,i)=>v===BigInt(exact[i])),'missed-entry subsets');
}
let rejected=false;
try {regimeTest([...even.slice(1),null]);} catch {rejected=true;}
requireCheck(rejected,'missing month');
requireCheck(missedEntries(0,[1]).maxGuaranteedMisses===null,'already nonpositive');
requireCheck(missedEntries(8,[8]).maxGuaranteedMisses===0,'cash tie is not positive');

const combined=jointStress(single.map((v,i)=>v+other[i]),[single,other]);
requireCheck(combined.byCount[0].retained===90n && combined.byCount[1].retained===0n,'no double subtraction of best trade');
const allocations=Array.from({length:4},(_,r)=>Array.from({length:59},(_,j)=>((r+2)*j+3*r)%17-7));
const active=even.map((_,j)=>allocations.reduce((a,t)=>a+t[j],0));
const joint=jointStress(active,allocations);
for(let k=0;k<=4;k++) {
  let minimum=Infinity;
  for(let window=-12;window<=47;window++) {
    if(window<0 && window!==-12)continue;
    for(let bits=0;bits<16;bits++) {
      const skip=allocations.map((_,i)=>Boolean(bits&(1<<i)));
      if(skip.filter(Boolean).length>k)continue;
      let amount=0;
      for(let i=0;i<4;i++)if(!skip[i]) {
        for(let j=0;j<59;j++)if(j<window || j>=window+12)amount+=allocations[i][j];
      }
      minimum=Math.min(minimum,amount);
    }
  }
  requireCheck(joint.byCount[k].retained===BigInt(minimum),'joint exhaustive oracle');
}
