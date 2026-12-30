"""Read-only independent consistency review of retained local aggregate evidence."""
import json,re,sys,time,hashlib
from pathlib import Path
from decimal import Decimal
from collections import Counter
HERE=Path(__file__).resolve().parent
P=HERE.parent
sys.path.insert(0,str(HERE))
from fixtures import QUOTE,ALPHABET,AMM,CLMM,CPMM,SPL,EXT
DOC='https://docs.raydium.io/api-reference/api-v3-endpoints/pools/list-pools-with-advanced-filters-v2'
TERMS='https://docs.raydium.io/resources/license'
CLOCK='582ea55b23b35fcb8b1abdeecdfc980d771081c6a700f6932b0d270184acc7d2'
CORE={'Plan.md','Timing.md','screen.py','visit.py','tests.py','docs/README.md','docs/Verified.json'}
COMMON=set('attempts pages experiment attribution service_terms documentation research_only private row_time_verified source_sha256 claim_sha256 status approved eligible_to_trade rows unique_bases shortlist'.split())
GOOD=set('assessed_ms complete_ms total_ms oldest_transport_ms more_available excluded duplicate_pool_ids eligible_pools supported_layouts other_pools_for_same_base quotes mints_with_shared_symbol reported_time_unknown missing_evidence'.split())
PAGE=set('page bytes body_sha256 sent_ms received_ms transport_ms effective_ms rows available_next forms'.split())
ENTRY=set('pool mint symbol token_program quote quote_mint tvl volume_24h observation_ms ambiguous_symbol'.split())
ISSUES=set('duplicate_pool pool program token chain mint layout metadata symbol spoof quote_metadata quote_pair alias time_stale time_unknown conflict activity low_tvl low_volume'.split())
def demand(ok):
    if not ok:raise ValueError('inconsistent retained fields')
def digest(b):return hashlib.sha256(b).hexdigest()
def encode(o):return (json.dumps(o,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False)+'\n').encode('ascii')
def pin(x):return type(x)is str and bool(re.fullmatch('[a-f0-9]{64}',x))
def get(path):
    demand(path.resolve()==path and path.is_relative_to(P) and path.is_file() and not path.is_symlink() and 0<path.stat().st_size<=2_000_000)
    return path.read_bytes()
def read(path,h):
    b=get(path)
    demand(pin(h)and digest(b)==h)
    out=json.loads(b)
    demand(type(out)is dict and encode(out)==b)
    return out
def count(n,lo=0,hi=2000):
    demand(type(n)is int and lo<=n<=hi)
    return n
def epoch(n):return count(n,10**12,10**13-1)
def totals(x,allowed):
    demand(type(x)is dict and set(x)<=set(allowed))
    return sum(count(i,1) for i in x.values())

def label(s):
    # Convert digit by digit in base 256 to check the decoded length independently.
    demand(type(s)is str and 32<=len(s)<=44 and not s.startswith('1'*32))
    demand(s not in [AMM,CLMM,CPMM,SPL,EXT,*[i[0] for i in QUOTE.values()]])
    little=[]
    for c in s:
        carry=ALPHABET.index(c)
        for k,v in enumerate(little):
            carry,little[k]=divmod(v*58+carry,256)
        if carry:little.append(carry)
    demand(len(little)+len(s)-len(s.lstrip('1'))==32)
    return s

def price(s,low):
    demand(type(s)is str and len(s)<=110 and re.fullmatch(r'[1-9][0-9]*(\.[0-9]+)?',s))
    d=Decimal(s)
    demand(low<=d<=10**15 and len(d.as_tuple().digits)<=64)
    return d

def examine(entries,o,n):
    demand(type(entries)is list and len(entries)==min(n,20))
    seen_mint=set()
    seen_pool=set()
    seen_quotes=Counter()
    time_missing=0
    names=Counter(row['symbol'].casefold() for row in entries)
    duplicate_labels=0
    last=None
    for r in entries:
        demand(type(r)is dict and set(r)==ENTRY)
        i=label(r['pool'])
        a=label(r['mint'])
        demand(i!=a and a not in seen_mint and i not in seen_pool)
        seen_mint.add(a)
        seen_pool.add(i)
        s=r['symbol']
        demand(type(s)is str and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,15}',s) and s.upper() not in {'SOL',*QUOTE})
        demand(r['token_program'] in ('SPL','Token-2022'))
        demand(type(r['quote'])is str and r['quote'] in QUOTE and r['quote_mint']==QUOTE[r['quote']][0])
        seen_quotes[r['quote']]+=1
        if r['observation_ms'] is None: time_missing+=1
        else: demand(-5000<=o['assessed_ms']-epoch(r['observation_ms'])<=120000)
        amb=r['ambiguous_symbol']
        demand(type(amb)is bool and (amb or names[s.casefold()]==1))
        if len(entries)==n:demand(amb==(names[s.casefold()]>1))
        duplicate_labels+=int(amb)
        order=(price(r['tvl'],10000).copy_negate(),price(r['volume_24h'],1000).copy_negate(),i)
        if last is not None:demand(last<order)
        last=order
    demand(not seen_mint.intersection(seen_pool))
    demand(all(o['quotes'].get(k,0)>=v for k,v in seen_quotes.items()))
    demand(time_missing<=count(o['reported_time_unknown'])<=time_missing+n-len(entries))
    demand(duplicate_labels<=count(o['mints_with_shared_symbol'])<=duplicate_labels+n-len(entries))
    demand(o['mints_with_shared_symbol']!=1)
    return time_missing

def review(o,start):
    demand(type(o)is dict and o['experiment']=='PIP-237' and o['attribution']=='Raydium API v3' and o['service_terms']==TERMS and o['documentation']==DOC)
    demand(o['research_only']is True and o['private']is True and o['row_time_verified']is False)
    demand(o['eligible_to_trade']is False and count(o['approved'],0,0)==0)
    demand(pin(o['source_sha256'])and pin(o['claim_sha256']))
    page_count=count(o['attempts'],0,2)
    pages=o['pages']
    demand(type(pages)is list and len(pages)<=page_count<=len(pages)+1)
    epoch(start)
    previous=None
    oldest=None
    nr=0
    supported=Counter()
    failed=o['status']=='stopped'
    for j,p in enumerate(pages,1):
        demand(type(p)is dict and set(p)==PAGE)
        demand(count(p['page'],1,2)==j and pin(p['body_sha256']))
        count(p['bytes'],1,12_000_000)
        nr+=count(p['rows'],1,1000)
        form=totals(p['forms'],('letters','numeric'))
        demand((form>0 or failed)and form<=p['rows'])
        supported.update(p['forms'])
        demand(type(p['available_next'])is bool)
        s,r,d=map(epoch,(p['sent_ms'],p['received_ms'],p['effective_ms']))
        demand(s>=start and not 9<=s//60000%60<=22 and 0<=r-s<=20000)
        if previous is not None:demand(previous['available_next']and s-previous['received_ms']>=3000)
        demand(r-120000<=d<=s and abs(count(p['transport_ms'],0,20000)-(r-s))<=1000)
        oldest=d if oldest is None else min(oldest,d)
        previous=p
    base=dict(source=o['source_sha256'],status=o['status'],attempts=page_count,transport_records=len(pages),eligible_to_trade=False,order_authority=False,
         limitation='Retained summary fields only. No page bodies, pool authenticity, current marks, fills or gains established.')
    if failed:
        demand(set(o)==COMMON|{'reason'} and type(o['reason'])is str and re.fullmatch('[a-z_]{1,32}',o['reason']))
        demand(o['rows'] is None and o['unique_bases']is None and o['shortlist']==[])
        return dict(**base,result='verified_stop',reason=o['reason'])
    demand(set(o)==COMMON|GOOD and page_count==len(pages)>0)
    demand(o['status']==('two_pages' if page_count==2 else 'one_page_only'))
    demand(o['more_available']is pages[-1]['available_next'] and (page_count==2 or not o['more_available']))
    stop,done=epoch(o['assessed_ms']),epoch(o['complete_ms'])
    demand(previous['received_ms']<=stop<=done)
    elapsed=count(o['total_ms'],0,56000)
    demand(start<=done-elapsed<=pages[0]['sent_ms'])
    demand(count(o['oldest_transport_ms'],0,120000)==done-oldest)
    demand(count(o['rows'])==nr)
    bad=totals(o['excluded'],ISSUES)
    eligible=count(o['eligible_pools'])
    demand(nr==bad+eligible)
    duplicate=count(o['duplicate_pool_ids'])
    repeats=o['excluded'].get('duplicate_pool',0)
    demand(duplicate*2<=repeats and bool(duplicate)==bool(repeats))
    layouts=totals(o['supported_layouts'],('numeric','letters'))
    demand(layouts>0 and layouts>=eligible and layouts<=nr-repeats)
    demand(all(supported[k]>=v for k,v in o['supported_layouts'].items()))
    n=count(o['unique_bases'])
    demand(eligible==n+count(o['other_pools_for_same_base'])and n==totals(o['quotes'],QUOTE))
    demand(type(o['missing_evidence']) is list and set(o['missing_evidence'])=={'independent observation time','on-chain token and pool checks','spendable size','buy and sale of same units','all costs','realized cash'})
    unknown=examine(o['shortlist'],o,n)
    return dict(**base,result='verified_summary_only',pages=len(pages),rows=nr,excluded=bad,pools=eligible,distinct_base_mints=n,shortlisted=min(n,20),
                missing_shortlist_time=unknown,total_ms=elapsed,oldest_transport_ms=done-oldest)

def inspect(pin1,pin2):
    method=read(P/'Freeze.json',pin1)
    demand(method['clock']==CLOCK and set(method['inputs'])==CORE)
    for k,v in method['inputs'].items():demand(digest(get(P/k))==v)
    for k,v in method['review'].items():
        demand(re.fullmatch(r'independent/[A-Za-z0-9._-]+',k)and digest(get(P/k))==v)
    o=read(P/'Snapshot.json',pin2)
    demand(o['source_sha256']==pin1)
    m=read(P/'Claim.json',o['claim_sha256'])
    demand(set(m)=={'pin','claimed_ms'}and m['pin']==pin1)
    demand(epoch(method['freeze_ms'])<=epoch(m['claimed_ms'])<=time.time_ns()//1000000)
    return dict(summary_sha256=pin2,code=digest(get(Path(__file__))),**review(o,m['claimed_ms']))

if __name__=='__main__':
    demand(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12) and __debug__)
    action,pin1,pin2=sys.argv[1:]
    demand(action in ('check','save')and pin(pin1)and pin(pin2))
    report=inspect(pin1,pin2)
    b=encode(report)
    if action=='save':
        target=HERE/'Verified.json'
        demand(target.resolve()==target)
        if not target.exists():
            with target.open('xb')as out:out.write(b)
        demand(get(target)==b)
    print('summary',digest(b),report['result'],report.get('rows'),report.get('distinct_base_mints'))
