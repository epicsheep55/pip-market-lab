// Use the scanner's exact explanations. USD marks and preflight notes carry no route evidence.
function quoteIssue(row){
  if(row?.quote_coverage!==false)return null;
  const status=typeof row.quote_status==='string'?row.quote_status.trim():'';
  const check=typeof row.quote_check==='string'?row.quote_check.trim():'';
  const reference=/^(?:not checked|wallet preflight only|no Jupiter USD mark|Jupiter USD \d+(?:\.\d+)?(?:e[+-]?\d+)?)$/i;
  if(['quote_status','quote_check'].some(k=>Object.hasOwn(row,k)&&typeof row[k]!=='string')||
     status&&check&&status!==check&&!reference.test(check))
    return {kind:'conflict',label:'Unverified',note:'Quote details conflict.'};
  const text=status||check;
  if(text==='Missing full entry and exit quotes')
    return {kind:'missing',label:'No pair',note:'Missing a complete buy and sell quote pair.'};
  if(/^(?:Entry|Exit) quote expired or missing$/.test(text))
    return {kind:'aged',label:'Expired or missing',note:text+'.'};
  const match=/^(entry|exit) (.+)$/.exec(text);
  if(!match)return null;
  const buy=match[1]==='entry',side=buy?'Buy':'Sell',kind=buy?'buy':'sell';
  const refused=side+' route refused. ';
  const unsupported=note=>({kind,label:'Unsupported',note:refused+note});
  switch(match[2]){
    case 'unsupported route split':return unsupported('Unsupported split or allocation details.');
    case 'unsupported intermediate asset':return unsupported('The route uses an unsupported intermediate token.');
    case 'unsupported SOL bridge':return unsupported('The swap through SOL is unsupported.');
    case 'route misses audited pool':return unsupported('The route failed the audited pool check.');
    case 'no supported Jupiter route':return unsupported('No supported Jupiter route was returned.');
    case 'expected a direct USDC route':return unsupported('The check requires a direct USDC route.');
    case 'no public Jupiter quote (HTTP 400)':return {kind,label:'Refused',note:refused+'No public Jupiter quote (HTTP 400).'};
    case 'missing or unsupported route':return {kind:'unclear',label:'Unverified',note:side+' route missing or unsupported.'};
    case 'unsupported or inconsistent route preview':return {kind:'unclear',label:'Unverified',note:side+' preview unsupported or inconsistent.'};
    case 'expired round trip':return {kind:'expired',label:'Expired',note:'The buy and sell check expired.'};
    case 'expired market evidence':return {kind:'expired',label:'Expired',note:side+' market data expired.'};
    default:return null;
  }
}
