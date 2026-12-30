// Offline deterministic fixtures only. No imports, account lookup or execution path.
// Integer arithmetic below uses 10^-8 microdollars for the valuation step.
const examples = () => {
  const scale = 100000000n, P = 723662n, quoteCap = 820000n;
  const min = (...a) => a.reduce((x,y) => x<y ? x : y);
  const max = (...a) => a.reduce((x,y) => x>y ? x : y);
  const ceil = (x,y) => (x+y-1n)/y;
  const transfer = x => x - min(1500n,ceil(x,500n)); // hypothetical 20 bp capped in base atoms
  const records = [];
  const assert = (ok, note) => { if(!ok) throw new Error(note); };
  // All identities describe one imaginary route. Two-way evidence must carry one proposal.
  const reference = Object.freeze({
    principal:723662, inputMinimum:420000, outputMinimum:420000, buyGrossMinimum:1000000, baseStep:500, sellDebit:998500,
    poolCredit:997000, entryLamports:50000, exitLamports:50000, newLock:1521825,
    solEntryCents:6129, solExitCents:6129, quoteAskPpm:1000000, quoteBidPpm:1000000,
    immediate:729791, adverse:729791, boundKey:'case-1', reverseKey:'case-1',
    lastRequiredReceiptMs:150, rankMs:2000, evaluatedMs:2150,
    marketIssuedMs:-87750, discoveryIssuedMs:-117500,
    deepExpiryMs:2300, buyExpiryMs:2600, reverseExpiryMs:2200, feeExpiryMs:3000,
    votes:[1,2,3,4,5,6,7,8,9,10], riskOne:true, riskTwo:true, migration:true,
    holder:true, lp:true, salePermitted:true, sameState:true, depthKnown:true
  });
  // A missing field remains missing. The reference is used only to generate counterexamples.
  function evaluate(x) {
    const refused=[],unknown=[];
    const result = {refused,unknown,userFunding:'unobserved',settlement:'unobserved'};
    for(const k of Object.keys(reference)){
      const v=x[k],t=typeof reference[k];
      if(v==null || typeof v!==t || (t==='number'&& !Number.isSafeInteger(v))
         || (t==='string'&&!v.length) || (k==='votes'&&!Array.isArray(v))) unknown.push(k);
    }
    // Conclusive public minimum failures remain visible even with no quote.
    if(Number.isSafeInteger(x.inputMinimum)&&Number.isSafeInteger(x.principal)
       && x.inputMinimum>x.principal) refused.push('input minimum');
    if(Number.isSafeInteger(x.outputMinimum)&&Number.isSafeInteger(x.immediate)
       && x.outputMinimum>x.immediate) refused.push('output minimum');
    if(unknown.length) return result;
    for(const k of Object.keys(reference)){
      if(typeof x[k]==='number'&&x[k]<0&&!['marketIssuedMs','discoveryIssuedMs'].includes(k)) refused.push(k);
    }
    if(x.baseStep===0 || min(BigInt(x.solEntryCents),BigInt(x.solExitCents),
        BigInt(x.quoteAskPpm),BigInt(x.quoteBidPpm))<=0n) refused.push('invalid scale or price');
    if(refused.length) return result;
    const check=(ok,reason)=>{if(!ok)refused.push(reason)};
    check(new Set(x.votes.filter(v=>Number.isInteger(v)&&v>=1&&v<=12)).size>=10,'votes');
    for(const k of ['riskOne','riskTwo','migration','holder','lp','salePermitted','sameState','depthKnown'])
      check(x[k],k);
    check(x.boundKey===x.reverseKey,'proposal');
    check(x.evaluatedMs>=x.lastRequiredReceiptMs+x.rankMs,'not ready');
    check([x.deepExpiryMs,x.buyExpiryMs,x.reverseExpiryMs,x.feeExpiryMs].every(t=>x.evaluatedMs<t),'expiry');
    for(const [t,age] of [[x.marketIssuedMs,90000],[x.discoveryIssuedMs,120000]])
      check(t<=x.lastRequiredReceiptMs && x.evaluatedMs-t<=age,'source age');
    check(BigInt(x.principal)===P,'size');
    const guaranteed=transfer(BigInt(x.buyGrossMinimum));
    check(guaranteed>0n && guaranteed===BigInt(x.sellDebit),'wallet debit');
    check(guaranteed%BigInt(x.baseStep)===0n,'dust');
    check(transfer(guaranteed)===BigInt(x.poolCredit),'pool credit');
    check(x.entryLamports<=50000 && x.exitLamports<=50000,'leg limit');
    const d = max(BigInt(x.quoteAskPpm),1000000n);
    const c = min(BigInt(x.quoteBidPpm),1000000n);
    const nativeIn = BigInt(x.solEntryCents)*1000n;
    const nativeOut = BigInt(x.solExitCents)*1000n;
    const X = BigInt(x.exitLamports)*nativeOut;
    const B = BigInt(x.entryLamports)*nativeIn;
    const L = BigInt(x.newLock)*nativeIn;
    const debit = P*d*100n;
    const C = debit+B+L;
    const G = BigInt(x.immediate)*c*100n, W = BigInt(x.adverse)*c*100n;
    const capped = min(G,W,97n*P*c);
    check(C<=quoteCap*scale,'opening cap');
    check(100n*(G-B-X)>=95n*debit,'principal floor');
    check(100n*(capped-X)>85n*C,'strict stop');
    // This is an evidence audit. Never confirm or infer actual available funds.
    result.requiredLamports=String(BigInt(x.entryLamports)+BigInt(x.exitLamports)+BigInt(x.newLock));
    result.openingUnits=String(C);
    result.stopMarginTimes100=String(100n*(capped-X)-85n*C);
    result.immediateLessFeesAndPrincipalUnits=String(G-B-X-debit);
    result.immediateLessUnreleasedLockUnits=String(G-B-X-debit-L);
    result.noRefundWholeQuote=String(ceil(C+X,c*100n));
    return result;
  }
  const cases=[
    ['reference',{},'modeled only'],
    ['one-unit minimum even without depth',{inputMinimum:1000000,depthKnown:null},'input minimum'],
    ['five-unit minimum',{inputMinimum:5000000},'input minimum'],
    ['output floor fails',{outputMinimum:729792},'output minimum'],
    ['unobserved reverse',{adverse:null},'unknown'],
    ['price only',{depthKnown:null,buyGrossMinimum:null,immediate:null},'unknown'],
    ['one atom short',{buyGrossMinimum:999999},'wallet debit'],
    ['resized but dusty',{buyGrossMinimum:999999,sellDebit:998499,poolCredit:996999},'dust'],
    ['wrong net credit',{poolCredit:996999},'pool credit'],
    ['new route',{reverseKey:'case-2'},'proposal'],
    ['repeated vote',{votes:[1,2,3,4,5,6,7,8,9,9]},'votes'],
    ['veto despite all yes',{riskTwo:false,votes:Array.from({length:12},(_,i)=>i+1)},'riskTwo'],
    ['no migration',{migration:false},'migration'],
    ['age limit inclusive',{marketIssuedMs:-87850,discoveryIssuedMs:-117850},'modeled only'],
    ['one ms late',{marketIssuedMs:-87851},'source age'],
    ['reverse expiry',{evaluatedMs:2200},'expiry'],
    ['rate jump',{solEntryCents:6130},'opening cap'],
    ['fee beyond leg ceiling',{entryLamports:50001},'leg limit'],
    ['last opening lamport',{newLock:1521838},'modeled only'],
    ['one more lock lamport',{newLock:1521839},'opening cap'],
    ['last insufficient adverse',{adverse:700063},'strict stop'],
    ['first sufficient adverse',{adverse:700064},'modeled only'],
    ['low quote previous',{quoteAskPpm:999800,quoteBidPpm:999800,adverse:700203},'strict stop'],
    ['low quote first',{quoteAskPpm:999800,quoteBidPpm:999800,adverse:700204},'modeled only'],
    ['capped value misses',{quoteBidPpm:995000,immediate:734000,adverse:734000},'strict stop'],
    ['capped value last fail',{quoteBidPpm:997309},'strict stop'],
    ['capped value first pass',{quoteBidPpm:997310},'modeled only']
  ];
  for(const [label,patch,status] of cases){
    const r=evaluate({...reference,...patch});
    assert(status==='unknown'?r.unknown.length>0:
         status==='modeled only'?(!r.refused.length && !r.unknown.length):r.refused.includes(status),label);
    records.push({label,...r});
  }
  const r=records[0];
  assert(r.openingUnits==='81999915425000' && r.requiredLamports==='1621825','native units');
  assert(r.immediateLessFeesAndPrincipalUnits==='0' && r.noRefundWholeQuote==='823064','cash');
  assert(r.stopMarginTimes100==='18883588875000','limiter');
  assert(records.every(r=>r.userFunding==='unobserved'&&r.settlement==='unobserved'),'scope');
  return {tested:records.length,records};
};
const report=examples();
console.log(JSON.stringify(report,null,2));
