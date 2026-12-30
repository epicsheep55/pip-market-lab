"""Offline scheduling with separate histories. Every world, market and outcome is synthetic."""
import os,sys,hashlib,itertools,copy
from types import SimpleNamespace
from collections import Counter,defaultdict
from dataclasses import replace
from tape import *
import stress as lab
from data import feeds
from data.review_memory import LastReview
from live.tokens import TOKEN_PROGRAM,TOKEN_2022,USDC,WSOL
from tests.test_actionable_rank import address,pool
from tests.test_repeat_preference import market
from agents.strength import warning
from data.migration import canonical_pump_address
from agents.proof import migration_problem
from functools import lru_cache
LOCK='8992233a864fd21d76cced6e5bca184b0f47cd1f65afba268c53577c7be4cda6'
def read_input():
    file=D/'tape-lock.json'
    check(digest(file)==LOCK)
    meta=json.loads(file.read_bytes())
    check(meta['plan']==digest(D/'Sequences.md'))
    for f,k in meta['sources'].items():check(digest(D/f)==k)
    data=D/'worlds.ndjson.gz'
    check(digest(data)==meta['inputs'])
    h=hashlib.sha256()
    with gzip.open(data,'rb')as stream:
        for j,line in enumerate(stream):
            h.update(line)
            r=json.loads(line)
            w,t=divmod(j,120)
            check(r==frame(w,t))
            yield r
    check(j+1==meta['rows']and h.hexdigest()==meta['raw'])
@lru_cache(maxsize=72)
def model(i,direct,venue):
    quote=USDC if direct else WSOL
    return market(8100+i,quote)if venue=='pumpswap'else pool(8100+i,quote_mint=quote)
def materialize(r,now):
    c=model(r['i'],r['direct'],r['venue'])
    price=r['price']/1e6
    return replace(c,observed_at=now-r['age'],creator=address(4100+r['issuer']),
        token_program=TOKEN_2022 if r['program']else TOKEN_PROGRAM,
        buys_5m=r['buys'],sells_5m=r['sells'],volume_5m=r['volume'],
        volume_1h=r['volume']*4,volume_median_5m=r['volume']/(2 if r['surge']else 1),
        liquidity_usd=r['depth'],change_5m=r['momentum'],price=price,
        closes=(price*.98,price*.99,price),migration_verified=False if r['rejected']else None,
        dev_dumps=1 if r['apparent_risk']else None)

from data.review_memory import CREATOR_SECONDS
def ident(c,r):
    return c.mint,c.pair,c.dex_id,c.quote_mint,c.token_program,c.creator,r['revision']
def code(p):
    return hashlib.sha256(body(p)).hexdigest()[:20]
def key(c):return c.mint,c.pair
class World:
    def __init__(self,candidate):
        self.proposed=candidate
        self.lookup={}
        self.recent={}
        self.warn=set()
        self.history={}
        self.last=0
    def sync(self,idmap):
        # Warnings follow the mint. Inspection conditions, observed evidence
        # and visits follow the precise current identity without listing gaps.
        removed=[]
        for m,item in self.lookup.items():
            if item!=idmap.get(m):
                removed.append(m)
                self.recent.pop(m,None)
                self.history.pop(item[:2],None)
        self.lookup=idmap
        check(all(k[0]in idmap and idmap[k[0]][:2]==k for k in self.history))
        check(set(self.recent)<=set(idmap))
        return removed
    def reserve(self,clock,cycle,offers,notice,retry):
        check(cycle==self.last+1)
        self.last=cycle
        by_id={r['i']:materialize(r,clock)for r in offers}
        labels={c.mint:i for i,c in by_id.items()}
        check(len(labels)==len(offers)==len(by_id))
        identmap={by_id[r['i']].mint:ident(by_id[r['i']],r)for r in offers}
        removed=self.sync(identmap)
        for i in notice:self.warn.add(model(i,False,'raydium').mint)
        flags=frozenset(self.warn)
        full=[c for c in by_id.values()if 0<=clock-c.observed_at<=120]
        retries=(key(by_id[retry]),) if retry in by_id else ()
        opts={'funded_search':True,'sol_price':61.29}
        api=vars(feeds)if self.proposed else lab.old

        check(feeds.MAX_AGE==120 and len(full)>=3)
        snapshots=self.history.copy(),self.recent.copy()
        valid,delayed=api['_rotate'](full,3,self.history,retries,clock,self.recent,**opts)
        check(1<=len(valid)<=len(full))
        # Pin only this isolated copy's module clock for ranking.
        scope=api['_shortlist'].__globals__
        prior=scope['time']
        scope['time']=SimpleNamespace(time=lambda:clock)
        try:
            chosen=api['_shortlist'](valid,3,cycle,self.recent.copy(),rechecks=retries,**opts)
        finally:scope['time']=prior
        earlier=tuple(chosen)
        if self.proposed:
            final=feeds.rotate_market_lead(chosen,valid,flags,self.recent,self.history,
                retries,cycle,clock,sol_price=61.29)
        else:
            final=lab.old['rotate_weak_lead'](chosen,full,self.history,self.recent,
                retries,cycle,clock)
            if final is chosen:
                final=lab.old['rotate_warned_lead'](chosen,valid,flags,self.recent,
                    self.history,retries,cycle,clock,migration_only=True,sol_price=61.29)
        check(tuple(chosen)==earlier and snapshots==(self.history,self.recent))
        check(len(chosen)==len(final)==len(set(c.mint for c in final))==min(3,len(valid)))
        check(all(c in full for c in final))
        if self.proposed:check(all(c in valid for c in final),'delayed choice')
        moves=[j for j in range(len(chosen))if final[j]!=chosen[j]]
        check(len(moves)<=1)
        for j in moves:
            check(key(chosen[j])not in retries and key(final[j])not in retries)
            if self.proposed:check(lab.opportunity(final[j],flags,clock),'inadmissible')
        for c in final:self.recent[c.mint]=cycle
        ii=lambda l:[labels[c.mint]for c in l]
        def seen(l):return [int(bool(lab.opportunity(c,flags,clock)))for c in l]

        status=('none' if retry is None else 'unlisted'if retry not in by_id else
                'time'if by_id[retry]not in full else 'reserved'if retry in ii(chosen)
                else 'not-selected')
        check((retry in ii(final))==(status=='reserved'))
        before=ii(chosen)
        record=dict(nominal=3,idle=3-len(final),before=before,after=ii(final),original_hints=seen(chosen),hints=seen(final),
            warnings=sorted(labels[m]for m in flags if m in labels),reserve=status,
            removed=len(removed),deferred=delayed,available=ii(valid),visible=ii(full),
            venues=len({c.dex_id for c in final}),rank=moves[0]+1 if moves else None,
            slots=[dict(i=labels[c.mint],identity=code(identmap[c.mint]),
                input_rank=full.index(c)+1,
                available_rank=valid.index(c)+1 if c in valid else None,
                hint=h)for c,h in zip(final,seen(final),strict=True)])
        return record,by_id
    def settle(self,clock,record,by_id,replies):
        chosen={s['i']:s for s in record['slots']}
        # Exogenous events arrive even when a pool wasn't chosen. A severity
        # warning from an actual inspection arrives on successful response only.
        timeline=sorted((e['lag'],int(i))for i,e in replies.items())
        for lag,cohort in itertools.groupby(timeline,key=lambda v:v[0]):
            group=[(i,replies[str(i)])for _,i in cohort]
            check(0<lag<30)
            end=clock+lag
            for i,r in group:
                c=by_id[i]
                if r['revision']:
                    self.sync({m:k for m,k in self.lookup.items()if m!=c.mint})
                if r['late'] or (i in chosen and r['severity'] and not r['drop']):
                    self.warn.add(c.mint)
            for i,r in group:
                if i not in chosen:continue
                c=by_id[i]
                age=end-c.observed_at
                check(0<=clock-c.observed_at<=120)

                slot=chosen[i]
                same=(c.mint in self.lookup and code(self.lookup[c.mint])==slot['identity'])
                received=not r['drop']
                current=same and received and age<=120
                candidate=current and lab.opportunity(c,self.warn,end)
                supported=bool(candidate and r['proof'])
                strict=supported and r['route']and r['safety']
                check(not supported or slot['hint'])
                k=key(c)
                old=self.history.get(k)
                written=False
                if current and (not old or c.observed_at>old.observed_at):
                    weak=max(c.buys_5m,c.sells_5m)*100>(c.buys_5m+c.sells_5m)*85
                    reason='ownership or lock' if not r['safety']else ''
                    repeat=bool(old and reason and old.reason==reason)
                    repeated_weak=bool(weak and old and old.weak_creator==c.creator and
                        0<end-old.at<=CREATOR_SECONDS and old.weak_at<end)
                    self.history[k]=LastReview(end,reason,c.price,c.volume_5m,c.liquidity_usd,
                        c.dex_id,c.quote_mint,repeat,c.observed_at,weak_creator=c.creator if weak else '',
                        weak_at=end if weak else 0,one_sided=repeated_weak)
                    written=True
                slot.update(lag=lag,age=age,received=received,same=same,warning=c.mint in self.warn,
                     current=current,written=written,eligible=bool(candidate),
                     supported=supported,strict=bool(strict))
        check(all('strict'in s for s in record['slots']))
        record['end_warnings']=sorted(i for i,c in by_id.items()if c.mint in self.warn)
    def cycle(self,r):
        plan,self_candidates=self.reserve(r['clock'],r['cycle'],r['offers'],r['notice'],r['retry'])
        self.settle(r['clock'],plan,self_candidates,r['replies'])
        return plan

def matched():
    for r in read_input():
        w=r['world']
        if r['cycle']==1:arms={'base':World(False),'preview':World(True)}
        yield dict(world=w,cycle=r['cycle'],**{k:a.cycle(r)for k,a in arms.items()})
def seal():
    files=['sequence2.py','seq_tests2.py','seq_metrics2.py','Definitions.md','Vacancies.md','sequence-lock.json','tape-lock.json',
           'suite-8dc8563a5f4b2538.json','offline/data/review_memory.py','offline/tests/test_repeat_preference.py',
           'offline/tests/test_actionable_rank.py']
    out={f:digest(D/f)for f in files}
    out['original_feed']=digest(lab.SRC)
    fixed(D/'sequence2-lock.json',body(out))
    return digest(D/'sequence2-lock.json')
def run(expected):
    check(expected==seal())
    raw=b''.join(body(x)for x in matched())
    out=D/'matched.ndjson.gz'
    fixed(out,gzip.compress(raw,mtime=0))
    check(gzip.decompress(out.read_bytes())==raw)
    fixed(D/'ledger-lock.json',body(dict(source=expected,ledger=digest(out),decoded=hashlib.sha256(raw).hexdigest(),
                                rows=120*24)))
    print(digest(D/'ledger-lock.json'),digest(out),len(raw))
if __name__=='__main__':
    if sys.argv[1:]==['freeze']: print(seal())
    elif len(sys.argv)==3 and sys.argv[1]=='run':run(sys.argv[2])
    else:raise SystemExit(1)
