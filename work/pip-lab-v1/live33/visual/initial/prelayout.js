// Display only. A quote check counts one candidate, never HTTP calls, votes or orders.
function quoteObservation(row){
  const status=typeof row?.quote_status==='string'?row.quote_status.trim():'';
  const check=typeof row?.quote_check==='string'?row.quote_check.trim():'';
  const stated=status||check,covered=row?.quote_coverage;
  const checked=/^(?:Jupiter )?two-way quote checked$/i;
  const done=checked.test(stated);
  if(covered===true){
    const recorded=/^Jupiter · \d+\.\d{2} → \d+\.\d{6} USDC min, before network costs · Highest impact (?:0\.\d{3}|1\.000|above 1)%$/;
    if(!done||['quote_status','quote_check'].some(k=>Object.hasOwn(row,k)&&typeof row[k]!=='string')||
       check&&!checked.test(check)&&!recorded.test(check))return 'conflict';
    return check.endsWith('above 1%')?'pairRisk':'pair';
  }
  if(done||covered!==false)return 'conflict';
  if(stated==='Quote skipped after a failed safety check')return 'safety';
  if(/^Quote skipped\b/.test(stated))return 'skip';
  if(/^Quote deferred\b/.test(stated))return 'defer';
  if(/\bImpact \d+(?:\.\d+)?% exceeds the 1% cap\b/i.test(stated))return 'impact';
  if(/quote expired|expired (?:quote|round trip|market evidence)/i.test(stated))return 'aged';
  if(/^(?:entry|exit) (?:no public Jupiter quote \(HTTP 400\)|unsupported|route misses|no supported Jupiter route)/i.test(stated))
    return /^entry/i.test(stated)?'buy':'sell';
  if(/timed out|rate limited|cooldown|connection (?:failed|timeout)/i.test(stated))return 'unavailable';
  return 'unknown';
}
function quoteReviewInfo(status,rows,current,now=Date.now()/1000){
  const kinds=rows.map(quoteObservation),total=kinds.length,m=status?.quote_monitor;
  const n=kind=>kinds.filter(value=>value===kind).length;
  const count=n('pair')+n('pairRisk'),skips=n('skip')+n('safety')+n('defer');
  const src=status?.sources,marks=typeof src?.Jupiter==='string'?src.Jupiter:'';
  const reports=typeof src?.RugCheck==='string'?/^(\d{1,3})\/(\d{1,3}) reports?$/.exec(src.RugCheck):null;
  const failure=typeof src?.['RugCheck detail']==='string'?/^([1-9]\d{0,2}) connection timeouts?$/.exec(src['RugCheck detail']):null;
  const detail=reports&&failure&&+failure[1]<=+reports[2]-reports[1]?failure[0]:'';
  const integer=v=>Number.isSafeInteger(v)&&v>=0&&v<=total;
  const consistent=m&&typeof m==='object'&&!Array.isArray(m)&&
    Number.isSafeInteger(m.cycle)&&m.cycle>=0&&m.cycle===status.cycle&&
    Number.isFinite(m.at)&&m.at>0&&m.at===status.at&&m.at<=now&&
    [m.skipped,m.requested,m.complete,m.failed].every(integer)&&
    m.skipped+m.requested===total&&m.complete+m.failed===m.requested&&
    m.complete===count&&m.skipped===skips&&!n('conflict')&&
    Number.isFinite(m.fresh_until)&&(count?m.fresh_until>0&&m.fresh_until<=m.at+60:m.fresh_until===0)&&
    !(count&&/^No quote requested$/i.test(marks));
  const bad=!!n('conflict')||m!==undefined&&!consistent;
  const lines=[];
  if(!current)lines.push('Earlier scan.');
  if(status?.risk_outage===true)lines.push('Risk data missing. Entries blocked.');
  if(bad)lines.push('Quote counts do not match this scan.');
  else if(consistent)lines.push('Candidates checked '+m.requested+' of '+total+' · '+m.skipped+' skipped · '+m.failed+' failed.');
  else if(!total||skips!==total)lines.push('Quote check count unavailable.');
  if(!total)lines.push('No candidates.');
  if(!bad&&(consistent&&m.requested===0||total&&skips===total))lines.push('No candidates sent for quotes.');
  if(n('safety'))lines.push('Safety check failed for '+n('safety')+'.');
  if(!consistent&&skips)lines.push(skips+' skipped.');
  if(n('defer'))lines.push('Pricing deferred.');
  if(n('buy'))lines.push('Buy route refused.');
  if(n('sell'))lines.push('Sell route refused.');
  if(n('impact')||n('pairRisk'))lines.push('Price impact over 1%.');
  if(n('aged'))lines.push('Quote expired or missing.');
  if(n('unavailable'))lines.push('Quote service unavailable or delayed.');
  if(count)lines.push(count+' two-way '+(count===1?'quote':'quotes')+' at review.');
  if(count&&consistent&&m.fresh_until<=now)lines.push('All recorded pairs expired.');
  else if(count&&consistent&&current&&status.risk_outage===false&&!n('pairRisk'))lines.push('Latest pair expiry still ahead.');
  else if(count)lines.push('Current validity unknown.');
  if(/\bUSD marks\b/.test(marks))lines.push('USD marks are reference prices only.');
  const label=bad?'Unverified':!total?'No reviews':!current?'Earlier scan':
    count&&consistent&&m.fresh_until<=now?'Expired':n('pairRisk')?'Risk flag':count===total?'At review':
    count?'Partial':skips===total?'Skipped':n('impact')?'Risk flag':n('buy')||n('sell')?'Refused':'Unverified';
  return {label,count,note:lines.join(' '),detail};
}
