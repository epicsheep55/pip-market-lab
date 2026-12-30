"""Price previews and time-correlated wallet notices for the local overnight report.

No RPC, trade, balance change, user identifiers or raw provider payloads.
Approval rows reference the separately verified, immutable market facts.
"""
from collections import Counter
import json, math, os, tempfile
from market_snapshot import (
    STATE, ROOT, MARKET, CLASS, FEE, RENT, TOKEN_2022, TOKEN_PROGRAM, WSOL, USDC,
    mh, sha, require, identity, path, guess
)

PRICE_FILE=ROOT/'night-prices-v2.json'
ROUTE='No compatible, low-impact swap route'
NOTICES={
    ROUTE:'No compatible route',
    'Rent and fees could immediately trigger the 15% hard stop':'Rent and stop check',
    'Immediate return route unavailable or too expensive':'Return quote rejected',
    'Return route would recover less than 95% after network fees':'Return below 95% after fees',
    'Entry and fees exceed size limits':'Size cap with fees',
    'Entry could immediately trip the equity breaker':'Equity check',
    'Return route requires unbudgeted wrapped SOL account rent':'Extra account deposit',
    'Quote expired':'Quote expired'
}

def decode(blob,approved,begin):
    require(blob.get('format')==2 and blob['start']==begin and blob.get('roster')==MARKET
            and blob['check']==sha(blob['facts']),'Unrecognized price archive')
    facts=blob['facts']
    by={z['id']:z for z in facts}
    require(len(facts)==len(by) and set(by)<=set(approved),'Unmatched archived preview')
    for k,z in by.items():
        a=approved[k]
        require(set(z)=={'id','principal','back','impact','first','last','two_accounts','floor_margin','candidate_rent','gas_units'}
             and z['candidate_rent'] in (RENT[165],RENT[170]) and type(z['gas_units'])is int and 1<=z['gas_units']<=50000
             and type(z['principal'])is int and 0<z['principal']<=10000000
             and type(z['back'])is int and z['back']>0
             and type(z['impact']) in (int,float) and math.isfinite(z['impact']) and 0<=z['impact']<=1
             and 0<=a['t']-z['last']<=180 and z['first']<=z['last'] and a['t']-z['first']<=180
             and type(z['two_accounts'])is bool and (z['floor_margin'] is None or math.isfinite(z['floor_margin'])),
             'Invalid saved preview')
    return by

def scan_preview(r,a):
    c=mh.evidence(r)
    require(r['approved']is True and r.get('reference_only') is False and r['roster']==MARKET
        and r['at']==a['t'] and sha(c.mint)==a['token'] and sha(identity(c))==a['pool']
        and r['cycle']==a['cycle'] and a['target']==r['amount'],'Approval source mismatch')
    e=r['evidence']
    require(e['quote_full'] is True and e['quote_status']=='verified'
          and a['route']=='covered_within_cap','Unverified approval price')
    # The exact wallet route, rent and USDC exchange rate are unavailable here.
    # For a sensitivity illustration only, assume the scanner notional at $1 USDC,
    # new token and (for SOL routes) wrapped SOL accounts and the low SOL rate.
    gas=r['plan'].get('gas_usd')
    require(guess(c.token_program,c.quote_mint,r['amount'],gas)==a['costs'],'Cost estimate mismatch')
    margin=None
    if a['costs'] and e['entry_quote_raw']==round(a['target']*1e6):
        native=(gas-.0001)/FEE
        deposit=RENT[170 if c.token_program==TOKEN_2022 else 165]+(RENT[165] if c.quote_mint==WSOL else 0)
        principal=e['entry_quote_raw']/1e6
        margin=round(.97*principal-FEE*native-.85*(principal+deposit*native),7)
    require(c.token_program in (TOKEN_2022,TOKEN_PROGRAM) and math.isfinite(gas) and 0<gas<=5,'Cost components')
    return dict(id=sha(a),candidate_rent=RENT[170 if c.token_program==TOKEN_2022 else 165],gas_units=round(gas*10000),
                principal=e['entry_quote_raw'],back=e['return_quote_raw'],impact=e['impact_pct'],
                first=e['quote_at'],last=e['exit_quote_at'],two_accounts=c.quote_mint==WSOL,floor_margin=margin)

def cache_previews(rows,begin):
    approved={sha(r):r for r in rows if r['approved']}
    require(PRICE_FILE.resolve()==PRICE_FILE,'Unexpected file path')
    if PRICE_FILE.exists():
        found=decode(json.loads(PRICE_FILE.read_bytes()),approved,begin)
    else:found={}
    missing={(r['cycle'],r['token']):k for k,r in approved.items() if k not in found}
    if missing:
        cutoff=min(approved[k]['t'] for k in missing.values())
        for r in mh.journal(STATE,cutoff+3600):
            if r['at']<cutoff:break
            if r.get('approved') is not True:continue
            k=missing.pop((r['cycle'],sha(r['mint'])),None)
            if k is not None:found[k]=scan_preview(r,approved[k])
            if not missing:break
        require(not missing,'Approval preview no longer available')
        data=list(found.values())
        blob=dict(format=2,start=begin,roster=MARKET,facts=data,check=sha(data))
        decode(blob,approved,begin)
        with tempfile.NamedTemporaryFile(mode='wb',dir=ROOT,delete=False)as f:
            f.write(json.dumps(blob,allow_nan=False,separators=(',',':')).encode())
            f.flush()
            os.fsync(f.fileno())
        os.replace(f.name,PRICE_FILE)
        require(decode(json.loads(PRICE_FILE.read_bytes()),approved,begin)==found,'Preview save mismatch')
    return found

def wallet_log(begin,now):
    try:
        text=(STATE/'execution.jsonl').read_bytes()
        if not text or not text.endswith(b'\n'):return []
        notices=[json.loads(x) for x in text.splitlines() if x]
        notices=[z for z in notices if begin<=z['at']<=now]
        if not notices or notices[0]['at']!=begin or notices[0].get('armed')is not True:return []
        if any(a['at']>b['at'] for a,b in zip(notices,notices[1:])):return []
        return notices
    except (ValueError,TypeError,KeyError,OSError):return []

def correlate(rows,events,view):
    # Wallet rejection notices contain no asset identifiers. Never infer which
    # order produced a notice if several approvals or possible exits overlap.
    signals=[r for r in rows if r['approved']]
    result={}
    if not view['complete']:return result
    buys=[x for x in view['swaps'] if x.get('side')=='Buy' and x.get('key')]
    for f in buys:
        possible=[r for r in signals if r['token']==f['key'] and 0<=f['at']-r['t']<120]
        if len(possible)==1:result[sha(possible[0])]=('Confirmed buy',f['at'])
    if view['positions'] or view['pending'] or not view.get('same_cash',False):return result
    if view['swaps'] or not events:return result
    for j,e in enumerate(events):
        if e.get('armed') is not False or e.get('pending') is not False:continue
        if e.get('message') not in NOTICES or j==0 or events[j-1].get('armed') is not True:continue
        possible=[r for r in signals if 0<=e['at']-r['t']<=30]
        if len(possible)!=1:continue
        a=possible[0]
        if events[j-1]['at']>a['t']:continue
        if any(r['cycle']>a['cycle'] and r['t']<=e['at'] for r in rows):continue
        if any(r['cycle']==a['cycle'] and r['token']!=a['token'] for r in signals):continue
        result.setdefault(sha(a),(NOTICES[e['message']],e['at']))
    return result

def move(rows,a,minutes):
    mature,changes,covered=path(rows,[a],minutes)
    if not mature:return 'Waiting'
    if not changes:return 'No reading'
    return format(changes[0],'+.2f')+'%'

def summarize(rows,view,begin,events=None,*,marks=()):
    approved=[a for a in rows if a['approved']]
    if not approved:return []
    prices=cache_previews(rows,begin)
    events=wallet_log(begin,view['seen']) if events is None else events
    associations=correlate(rows,events,view)
    observed=sorted([*rows,*marks],key=lambda x:x['t'])
    result=[]
    for a in approved:
        k=sha(a)
        preview=prices[k]
        observation,at=associations.get(k,('No clear match',None))
        result.append(dict(signal=a,preview=preview,notice=observation,at=at,
                      m15=move(observed,a,15),m60=move(observed,a,60)))
    return result
