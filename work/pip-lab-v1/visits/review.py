"""One aggregate observation. No runtime imports, wallet, network or writes to the app."""
from pathlib import Path
import datetime as dt,hashlib,json,math,time,sys,collections,re
HERE=Path(__file__).resolve().parent
STATE=HERE.parents[2]/'outputs/crypto_consensus/runtime/mainnet'
INITIAL=1798413000
BASE=INITIAL+1200
INTERVALS=[(INITIAL,BASE)]+[(BASE+k*5400,BASE+(k+1)*5400)for k in range(4)]
VERSION='strength-pool-v1'
NAMES=('WHALE_TRACKER','DEV_WATCHER','RUG_GUARD','X_SENTIMENT','VOLUME_ANALYST','LIQUIDITY_WARDEN','TG_SCANNER','MIGRATION','POSITION_SIZER','SNIPER_EXEC','EXIT_MANAGER','MACRO_CHIEF')
VETOES=('RUG_GUARD','MACRO_CHIEF')
MINIMUM={'RUG_GUARD','MACRO_CHIEF','MIGRATION','LIQUIDITY_WARDEN','SNIPER_EXEC','POSITION_SIZER','EXIT_MANAGER','DEV_WATCHER'}
WAIT={'X_SENTIMENT':'Need three prices in this pool, each five to ten minutes apart',
      'TG_SCANNER':'Need three distinct pool readings spanning at least ten minutes',
      'DEV_WATCHER':'Need three separate holder checks over at least ten minutes'}
MAPPING={'observed_at':'observed_at','price':'price','depth':'liquidity_usd','audit_at':'audit_at','top':'top10_pct','largest':'largest_pct','mint_disabled':'mint_disabled','freeze_disabled':'freeze_disabled','safe':'contract_safe'}
def strict(value,label='invalid input'):
    if not value:raise ValueError(label)
def num(v):return type(v)in(int,float)and math.isfinite(v)
def enc(d):return json.dumps(d,allow_nan=False,ensure_ascii=True,sort_keys=True,separators=(',',':')).encode()
def sha(x):return hashlib.sha256(x).hexdigest()
def write(p,data):
    strict(p==p.resolve()and p.parent==HERE and not p.is_symlink())
    b=enc(data)+b'\n'
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    strict(p.read_bytes()==b,'immutable')
    return sha(b)
def unique_pairs(pairs):
    out={}
    for k,v in pairs:
        if k in out:raise ValueError('duplicate fields')
        out[k]=v
    return out
def decode(b):return json.loads(b,object_pairs_hook=unique_pairs)
def point(v,at):
    e=v['evidence'];pool=tuple(e[k]for k in ('mint','pair','quote_mint','dex_id','token_program'))
    strict(all(type(q)is str and 0<len(q)<=128 for q in pool),'identity')
    return dict(pool=pool,cycle=v['cycle'],at=at,**{k:e[q]for k,q in MAPPING.items()})
def parse(v):
    strict(v['mode']=='live'and v['source']=='live'and v['reference_only'] is False)
    strict(v['event']in ('skip','approval')and (v['event']=='approval')==v['approved'])
    strict(type(v['cycle'])is int and v['cycle']>0 and num(v['at']))
    strict(v['roster'] in ('flip12-v1',VERSION)and v['faults']==[])
    e=v['evidence']
    strict(sha(enc(e))==v['evidence_hash']and e['source']=='live'and all(e[k]==v[k]for k in ('symbol','mint','price')))
    strict(num(v['price'])and v['price']>0)
    votes=v['votes']
    strict(type(votes)is list and len(votes)==12)
    strict(all(type(x)is dict and set(x)=={'agent','vote','reason','confidence'}
            and x['vote']in('YES','NO')and type(x['confidence'])is int and 0<=x['confidence']<=100
            and type(x['reason'])is str and 1<=len(x['reason'])<=512 and x['reason'].strip()for x in votes))
    strict({x['agent']for x in votes}==set(NAMES))
    yes={x['agent']for x in votes if x['vote']=='YES'}
    reasons={x['agent']:x['reason']for x in votes}
    strict(type(v['yes'])is int and v['yes']==len(yes)and v['vetoes']==[k for k in VETOES if k not in yes])
    strict(type(v['approved'])is bool and (not v['approved']or(v['yes']>=10 and not v['vetoes'] and(v['roster']!=VERSION or MINIMUM<=yes))))
    q=point(v,v['at'])
    if v['roster']==VERSION:
        strict(num(v.get('market_at'))and 0<v['market_at']<=v['at'])
        strict(type(v.get('market_hash'))is str and re.fullmatch('[0-9a-f]{64}',v['market_hash']))
    return dict(observed=q,cur=point(v,v.get('market_at',v['at'])),at=v['at'],pool=q['pool'],market=v['roster']==VERSION,
       cycle=q['cycle'],approved=v['approved'],yes=yes,waiting={k for k,t in WAIT.items()if k not in yes and reasons[k]==t},
       flagged=reasons['DEV_WATCHER']=='Issuer warning on this token. Entry blocked.',digest=v.get('market_hash'))
def source(a,b):
    strict(STATE==STATE.resolve())
    rows=[];bad=collections.Counter()
    files=[STATE/('decisions'+tag+'.jsonl')for tag in ('.3','.2','.1','')]
    before={p:p.stat().st_ino for p in files if p.is_file()}
    strict(before and files[-1]in before)
    for p in before:
        strict(p==p.resolve()and p.stat().st_size<=9*1024*1024)
        with p.open('rb')as f:
            for line in f:
                if not line.endswith(b'\n'):
                    bad['incomplete_file_tail']+=1;continue
                try:v=decode(line)
                except (ValueError,TypeError,RecursionError):bad['unreadable_line']+=1;continue
                if not isinstance(v,dict) or not num(v.get('at')):bad['unlocated']+=1;continue
                if not a-3630<=v['at']<b:continue
                if v.get('reference_only')is not False or v.get('source')!='live' or v.get('event')in('error','breaker'):
                    if v['at']>=a:bad['reference_or_other']+=1
                    continue
                try:rows.append(parse(v))
                except (KeyError,TypeError,ValueError,OverflowError):
                    bad['invalid_evidence' if v['at']>=a else 'invalid_lookback']+=1
    strict(before=={p:p.stat().st_ino for p in files if p.is_file()},'journal rotation in progress')
    return rows,bad
def fresh(t,now,age):return num(t)and num(now)and 0<=now-t<=age
def marks(points,holder):
    field='audit_at'if holder else 'observed_at'
    labels=['top','largest','mint_disabled','freeze_disabled','safe'] if holder else ['price','depth']
    stamp=points[-1][field];by={}
    for p in points:
        t=p[field]
        if not fresh(t,p['at'],120)or not fresh(t,stamp,3600):continue
        value=tuple(p[q]for q in labels)
        if t in by and (value!=by[t] or any(type(q)is not type(v)for q,v in zip(value,by[t]))):return False,False
        by[t]=value
    if stamp not in by or len(by)<3 or stamp-min(by)<600:return False,False
    if holder:return True,False
    return True,any(300<=stamp-middle<=600 and any(300<=middle-first<=600 for first in by)for middle in by)
def observe(v,prior):
    p=v['cur'];at=p['at']
    earlier=[q for q in prior if fresh(q['at'],at,3600)]
    valid=all(u['at']<w['at'] and u['cycle']<w['cycle'] for u,w in zip(earlier,earlier[1:]+[p]))
    history=dict(current=p,previous=earlier,flagged=v['flagged'],verified=True)
    valid=valid and sha(enc(dict(version=VERSION,history=history)))==v['digest']
    prices,intervals=marks(earlier+[p],False)if valid else(False,False)
    holders=marks(earlier+[p],True)[0]if valid else False
    actual=v['yes']
    possible=actual|v['waiting']
    return dict(history_consistent=valid,three_prices=prices,paired_intervals=intervals,three_audits=holders,
         times_present=prices and holders and intervals,both_veto_yes=set(VETOES)<=actual,
         actual_pattern=MINIMUM<=actual and len(actual)>=10,stored_approvals=v['approved'],
         timing_ceiling=MINIMUM<=possible and len(possible)>=10,
         new_ceiling=MINIMUM<=possible and len(possible)>=10 and not(MINIMUM<=actual and len(actual)>=10),
         smart_and_volume={'VOLUME_ANALYST','WHALE_TRACKER'}<=actual,waiting_all=len(v['waiting'])==3)
def roll(items):
    counts=lambda k:sum(int(f[k])for v,f in items)
    names=('history_consistent','three_prices','paired_intervals','three_audits','times_present','both_veto_yes','actual_pattern','stored_approvals','timing_ceiling','new_ceiling','smart_and_volume','waiting_all')
    return dict(rows=len(items),pools=len({v['pool']for v,f in items}),cycles=len({v['cycle']for v,f in items}),
       histogram=[sum(len(v['yes'])==n for v,f in items)for n in range(13)],
       best=max((len(v['yes'])for v,f in items),default=None),
       best_full=max((len(v['yes'])for v,f in items if MINIMUM<=v['yes']),default=None),
       waiting={k:sum(k in v['waiting']for v,f in items)for k in sorted(WAIT)},
       negative={k:sum(k not in v['yes']for v,f in items)for k in NAMES},**{k:counts(k)for k in names})
def aggregate(rows,errors,a,b):
    key=lambda x:(x['cycle'],x['pool'][0])
    dup=collections.Counter(map(key,rows))
    memo=collections.defaultdict(list)
    out=[]
    for v in sorted(rows,key=lambda t:(t['at'],t['cycle'])):
        if dup[key(v)]>1:
            errors['duplicate']+=1;continue
        if v['market']and a<=v['at']<b:out.append((v,observe(v,memo[v['pool']])))
        elif a<=v['at']<b:errors['other_roster']+=1
        memo[v['pool']].append(v['observed'])
    ts=[a]+[v['at']for v,f in out]+[b]
    return dict(start=a,end=b,excluded=dict(errors),all=roll(out),seven=roll([(v,f)for v,f in out if len(v['yes'])>=7]),
       mandatory_except_holder=roll([(v,f)for v,f in out if MINIMUM-{'DEV_WATCHER'}<=v['yes']]),
       largest_absence_seconds=math.ceil(max(y-x for x,y in zip(ts,ts[1:]))))
def design():
    return dict(intervals=INTERVALS,sources={p:sha((HERE/p).read_bytes())for p in ['Plan.md','review.py','test_review.py']})
def main():
    lock=HERE/'Design.json'
    if sys.argv[1:]==['freeze']:
        strict(time.time()<BASE and not lock.exists())
        print(write(lock,dict(plan=design(),at=time.time())))
    else:
        tag,pin=sys.argv[1:]
        strict(tag in '01234' and len(tag)==1)
        h=lock.read_bytes()
        strict(sha(h)==pin and enc(decode(h)['plan'])==enc(design()))
        a,b=INTERVALS[int(tag)]
        strict(time.time()>=b+25,'period still open')
        rows,errors=source(a,b)
        data=dict(summary=aggregate(rows,errors,a,b),pin=pin)
        print('report',tag,write(HERE/('window-'+tag+'.json'),data))
        print(data['summary']['excluded'],data['summary']['largest_absence_seconds'])
        for k in ('all','seven','mandatory_except_holder'):print(k,data['summary'][k])
if __name__=='__main__':main()
