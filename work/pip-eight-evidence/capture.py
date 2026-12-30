"""Read the scanner's completed public market decisions. Keep numbers and enum flags only."""
from pathlib import Path
import hashlib,json,sys,time,re,math
from datetime import datetime,timezone
from collections import Counter
ROOT=Path(__file__).resolve().parent
APP=ROOT.parents[1]/'outputs'/'crypto_consensus'
sys.path.insert(0,str(APP))
from core.market_history import journal,evidence,open_index
from agents.strength import warning
from core.models import VETOES, AGENTS
from live.tokens import USDC,WSOL,TOKEN_2022,TOKEN_PROGRAM
STATE=APP/'runtime'/'mainnet'
def require(v):
    if not v: raise ValueError('Invalid market data or study condition')
def blob(x):
    return json.dumps(x,allow_nan=False,sort_keys=True,separators=(',',':')).encode('ascii')
def sha(x):return hashlib.sha256(x).hexdigest()
def save(p,x):
    require(p.resolve()==p and p.is_relative_to(ROOT))
    with p.open('xb') as f:f.write(blob(x))
def fetch(end=0):
    now=time.time()
    st=open_index(STATE)
    archive=list(journal(STATE))
    data=[];seen=set()
    for r in reversed(archive):
        if end and r['at']>=end:continue
        c=evidence(r)
        if c.source!='live' or c.quote_mint not in (WSOL,USDC):continue
        identity=sha(blob([c.mint,c.pair,c.quote_mint,c.dex_id,c.token_program]))
        k=r['cycle'],r['mint']
        require(k not in seen and c.observed_at<=r['at']<=now+1)
        seen.add(k)
        yes=sorted(x['agent']for x in r['votes'] if x['vote']=='YES')
        require(len(r['votes'])==12 and set(v['agent']for v in r['votes'])==set(AGENTS))
        require(all(v['vote'] in ('YES','NO') for v in r['votes']))
        safe=re.sub('[^A-Za-z0-9._-]+','',str(c.symbol))[:15] or 'token'
        data.append(dict(t=r['at'],obs=c.observed_at,cycle=r['cycle'],p=c.price,name=safe,id=identity,
            tag=sha(c.mint.encode()),usdc=c.quote_mint==USDC,kind={TOKEN_PROGRAM:1,TOKEN_2022:2}.get(c.token_program,0),
            yes=yes,guards=set(VETOES)<=set(yes),blocked=warning(c),ref=r['reference_only'],passed=r['approved'],
            depth=c.liquidity_usd,v5=c.volume_5m,v60=c.volume_1h,b5=c.buys_5m,s5=c.sells_5m,
            buy=c.buy_share_pct,delta=c.change_5m,delta60=c.change_1h,whales=c.whale_wallets,net=c.whale_net_usd,
            vol=c.volatility_pct,btc=c.btc_change_pct,sol=c.sol_change_pct,top=c.top10_pct,largest=c.largest_pct,
            quoted=c.quote_full,amt=c.entry_quote_raw,qty=c.tokens_quote_raw,back=c.return_quote_raw,
            impact=c.impact_pct,stamp=c.quote_at,exit=c.exit_quote_at,
            amount=r.get('amount'),digest=r['evidence_hash']))
    return dict(read=now,flags=sorted(sha(m.encode())for m in st),rows=data)
if __name__=='__main__':
    label=sys.argv[1]
    require(re.fullmatch('baseline|validation[0-9]{1,2}',label))
    packet=fetch()
    r=packet['rows']
    print(len(r),sum(x['passed']for x in r),sum(x['guards']for x in r),sum(x['usdc']for x in r),r[0]['cycle'],r[-1]['cycle'])
    print(sha(blob(packet)))
    save(ROOT/(label+'.json'),packet)
