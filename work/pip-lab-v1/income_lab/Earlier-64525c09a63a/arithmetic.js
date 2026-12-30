'use strict';
// Money is in USD, with high internal precision. Rates are hundredths of a percent.
const Q=10n**52n;
const qdiv=(x,y)=>(x+y/2n)/y;
const up=(x,y)=>x<=0n?0n:(x+y-1n)/y;
const monthly=bp=>{
 const n=BigInt(10000+bp)*Q**12n/10000n;
 let low=0n,high=2n*Q;
 while(high-low>1n){const middle=(low+high)/2n;if(middle**12n<=n)low=middle;else high=middle}
 return (low+high)**12n<=n*4096n?high:low;
};
function target(m,rate){return up(120000n*BigInt(m),BigInt(rate))}
function savings(m,w,y,g,c){
 const need=target(m,w);
 const factor=monthly(g);
 const yearly=BigInt(10000+g);
 const series=[];
 let annuity,alone,together,principal;
 for(let i=0;i<=y;i++){
   const p=yearly**BigInt(i),d=10000n**BigInt(i);
   alone=qdiv(8n*Q*p,d);
   annuity=g===0?BigInt(i)*12n*Q:qdiv((p>=d?p-d:d-p)*Q*Q,d*(factor>Q?factor-Q:Q-factor));
   together=alone+annuity*BigInt(c);
   principal=(8n+12n*BigInt(i)*BigInt(c))*Q;
   series.push({index:i,value:together,principal});
 }
 return {need,alone,together,principal,required:up(need*Q-alone,annuity),
   monthlyDraw:qdiv(together*BigInt(w),120000n),series};
}
function path(m,capital,first){
 const distribution=BigInt(m)*Q;
 const changes=first?[3200,-800]:[-800,3200];
 let cash=BigInt(capital)*Q,paid=0n,missed=null;
 const points=[cash];
 for(const bp of changes){
   const step=monthly(bp);
   for(let j=0;j<12;j++){
     cash=qdiv(cash*step,Q);
     const withdrawal=cash<distribution?cash:distribution;
     if(withdrawal<distribution&&missed===null)missed=points.length;
     cash-=withdrawal;
     paid+=withdrawal;
     points.push(cash);
   }
 }
 return {end:cash,paid,missed,shortfall:distribution*24n-paid,points};
}
function parseInput(raw,signed,decimal,min,max){
 const s=raw.trim();
 if(s.length>16)return null;
 const rule=decimal?(signed?/^-?\d+(?:\.\d{1,2})?$/:/^\d+(?:\.\d{1,2})?$/):/^\d+$/;
 if(!rule.test(s))return null;
 const [digits,tail='']=s.replace('-','').split('.');
 const value=decimal?(s.startsWith('-')?-1:1)*(Number(digits)*100+Number(tail.padEnd(2,'0'))):Number(digits);
 return Number.isSafeInteger(value)&&value>=min&&value<=max?value:null;
}
function pctValue(m,b,n=1){
 const scaled=10000n*BigInt(m)*BigInt(n),rounded=qdiv(scaled,BigInt(b));
 if(rounded===0n)return '<0.01%';
 return (rounded/100n).toLocaleString('en-US')+(rounded%100n===0n?'':'.'+String(rounded%100n).padStart(2,'0'))+'%';
}
function fmt(amount,places=2){
 const unit=10n**BigInt(places),v=qdiv(amount*unit,Q);
 return '$'+(v/unit).toLocaleString('en-US')+(places?'.'+String(v%unit).padStart(places,'0'):'');
}
const compact=amount=>{
 if(amount<1_000_000_000_000n*Q)return fmt(amount,amount>=100_000_000n*Q?0:2);
 return '$'+(Number(amount)/Number(Q)).toExponential(3).replace('e+',' × 10^');
};
const dollars=integer=>fmt(BigInt(integer)*Q,0);
