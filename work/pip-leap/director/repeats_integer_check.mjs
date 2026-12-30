function recomputeNamedSchedule(){
 let n=0,h=0,original=0n,effect=0n,base=0n,ways=1n
 const scale=2520n*2520n
 const code=(i,j)=> Math.floor(i/((j%3)+2))%3
 const has=(i,j)=>i!==12&&i!==29&&i!==48&&(i+2*j)%7!==0
 function binomial(k,m){
   let c=1n
   for(let l=1n;l<=m;l++)c=c*(k-l+1n)/l
   return c
 }
 for(let i=9;i<=60;i++){
   if([16,33,34,55].some(x=>i>=x&&i<=x+2)||[14,27,38,54].includes(i))continue
   let m=0n,k=0n,net=0n,skip=0n
   for(let j=0;j<9;j++){
     if(!has(i,j))continue
     const r=code(i,j)
     const move=BigInt((i*(37+11*j)+29*j+13*r)%211-105)
     const q=998n*(10000n+move)-10000000n
     k++;net+=q
     if([i-1,i-2].some(t=>has(t,j)&&r===code(t,j))){m++;skip+=q}
   }
   if(!k)continue
   n++;h+=Number(m)
   original+=net*scale/k
   effect-=skip*scale/k
   base-=net*m*scale/(k*k)
   ways*=binomial(k,m)
 }
 const pp=v=>Number(v)/Number(scale*100000n*BigInt(n))
 return {starts:n,repeat:h,original:pp(original),effect:pp(effect),benchmark:pp(base),excess:pp(effect-base),schedules:String(ways)}
}

console.log(JSON.stringify(recomputeNamedSchedule(),null,2))
