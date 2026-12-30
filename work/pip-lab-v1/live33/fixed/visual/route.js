// Only the published reasons below identify a rejected route. Marks are reference prices.
function quoteIssue(row){
  if(row?.quote_coverage!==false)return null;
  const status=textValue(row.quote_status),check=textValue(row.quote_check),text=status||check;
  const mark=/^Jupiter USD (\d+(?:\.\d+)?(?:e[+-]?\d+)?)$/.exec(check);
  const reference=['not checked','wallet preflight only','no Jupiter USD mark'].includes(check)||
    mark&&mark[1].split('e')[0].replace('.','').replace(/^0+/,'').length<=7&&
      +mark[1]>=1e-20&&+mark[1]<=1e10;
  const unknown={kind:'unknown',label:'Unverified',note:'Quote details could not be verified.'};
  if(['quote_status','quote_check'].some(k=>Object.hasOwn(row,k)&&typeof row[k]!=='string')||
     status&&check&&status!==check&&!reference)
    return {kind:'conflict',label:'Unverified',note:'Quote details conflict.'};
  if(/^Quote (?:skipped|deferred) /.test(text)||text==='Indicative route unavailable')return null;
  if(text==='Missing full entry and exit quotes')
    return {kind:'missing',label:'No pair',note:'Missing a complete buy and sell quote pair.'};
  if(/^(?:Entry|Exit) quote expired or missing$/.test(text))
    return {kind:'aged',label:'Expired or missing',note:text+'.'};
  // Compare the digits directly. Number("1.000000000000000001") rounds to 1.
  const hit=/^(?:(entry|exit) (unsupported SOL bridge|unsupported intermediate asset|route misses audited pool) · |(?:Jupiter estimate · |entry |exit ))?Impact ([1-9]\d{0,2})(?:\.(\d{1,38}))?% exceeds the 1% cap( on (?:entry · exit quote skipped|exit))?$/.exec(text);
  if(hit){
    const integer=+hit[3],fraction=/[1-9]/.test(hit[4]||'');
    if((hit[1]&&hit[4]?.length>18)||integer>100||integer===100&&fraction||integer===1&&!fraction||
       hit[5]&&/^(?:entry|exit) /.test(text))return unknown;
    if(!hit[1])return null;
  }
  const match=hit||/^(entry|exit) (.+)$/.exec(text);
  const fallback=/unsupported|route|expired|no public Jupiter quote|exceeds the .*cap/i.test(text)?unknown:null;
  if(!match)return fallback;
  const side=match[1]==='entry'?'Buy':'Sell',kind=side==='Buy'?'buy':'sell';
  const refused=(reason,label='Unsupported')=>{
    const note=side+' route refused. '+reason;
    if(!hit)return {kind,label,note,side,reason};
    const value=hit[3]+(hit[4]?'.'+hit[4]:'');
    return {kind:'impact',label:'Risk flag',note,side,reason,detail:note+' Price impact '+value+'% exceeded the 1% cap.'};
  };
  switch(match[2]){
    case 'unsupported route split':return refused('Unsupported split or allocation details.');
    case 'unsupported intermediate asset':return refused('The route uses an unsupported intermediate token.');
    case 'unsupported SOL bridge':return refused('The swap through SOL is unsupported.');
    case 'route misses audited pool':return refused('The route failed the audited pool check.');
    case 'no supported Jupiter route':return refused('No supported Jupiter route was returned.');
    case 'expected a direct USDC route':return refused('The check requires a direct USDC route.');
    case 'no public Jupiter quote (HTTP 400)':return refused('No public Jupiter quote (HTTP 400).','Refused');
    case 'missing or unsupported route':return {kind:'unclear',label:'Unverified',note:side+' route missing or unsupported.'};
    case 'unsupported or inconsistent route preview':return {kind:'unclear',label:'Unverified',note:side+' preview unsupported or inconsistent.'};
    case 'expired round trip':return {kind:'expired',label:'Expired',note:'The buy and sell check expired.'};
    case 'expired market evidence':return {kind:'expired',label:'Expired',note:side+' market data expired.'};
    default:return fallback;
  }
}
