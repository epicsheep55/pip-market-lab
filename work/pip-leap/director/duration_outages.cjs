// Schedule-only bounds for all-team marker loss. Does not read files or observations.
// A one in a bit position means a lost response. At time t, a start that
// opened t-far is complete when its current and two earlier bits are clear.
// Keep only the last far bits and a count of lost responses.
const exactCoverage = (n=31,near=2,far=11)=>{
 const N=n+far,S=1<<far,B=S*(N+1),slots=(1<<(far-1))|(1<<(far-near-1));
 let low=new Uint8Array(B).fill(255),high=new Uint8Array(B),low2=new Uint8Array(B),high2=new Uint8Array(B);
 low[0]=0;
 for(let t=0;t<N;t++){
  low2.fill(255);high2.fill(0)
  for(let lost=0;lost<=t;lost++)for(let mask=0;mask<S;mask++){
    let p=lost*S+mask;
    if(low[p]==255)continue;
    let ok=+(t>=far&&!(mask&slots)),next=lost*S+((mask<<1)&(S-1));
    low2[next]=Math.min(low2[next],low[p]+ok);high2[next]=Math.max(high2[next],high[p]+ok)
    low2[next+1+S]=Math.min(low2[next+1+S],low[p]);high2[next+1+S]=Math.max(high2[next+1+S],high[p])
  }
  ;[low,low2]=[low2,low];[high,high2]=[high2,high]
 }
 return Array.from({length:N+1},(_,i)=>[i,Math.min(...low.subarray(i*S,(i+1)*S)),Math.max(...high.subarray(i*S,(i+1)*S))])
}

// Exhaustively test every availability mask on 120 smaller schedules.
const enumerateSmall = (f)=>{
 let cases=0;
 for(let n=1;n<=8;n++)for(let far=2;far<=6;far++)for(let near=1;near<far;near++){
  let N=n+far;
  let bounds=Array.from({length:N+1},(_,k)=>[k,255,0]);
  for(let mask=0;mask<(1<<N);mask++){
    let lost=0,kept=0;
    for(let j=0;j<N;j++)lost+=(mask>>j)&1;
    for(let j=0;j<n;j++)if(!(mask&(1<<j|1<<j+near|1<<j+far)))kept++;
    bounds[lost][1]=Math.min(bounds[lost][1],kept)
    bounds[lost][2]=Math.max(bounds[lost][2],kept)
    cases++
  }
  if(JSON.stringify(f(n,near,far))!=JSON.stringify(bounds))throw Error('mismatch')
 }
 return cases
}

function verifyCalendar() {
  const span=exactCoverage();
  const checks=enumerateSmall(exactCoverage);
  if(checks!==263160 || span.length!==43 || span[13][1]!==0 ||
     span[13][2]!==20 || span[12][1]!==1 || span[1][1]!==28)throw Error("unexpected bounds");
  return {checks,columns:["lost follow-ups","matched minimum","matched maximum"],span}
}
if(typeof module!=="undefined"){
  module.exports={exactCoverage,verifyCalendar}
  if(require.main===module)console.log(JSON.stringify(verifyCalendar(),null,2))
}
