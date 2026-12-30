"""Observe two simulated instants. No second fallback, worker or candidate update."""
from dataclasses import replace,asdict
from copy import deepcopy
from datetime import datetime
from pathlib import Path
import itertools,runpy,sys,json,hashlib

HERE=Path(__file__).resolve().parent
DESIGN='6de0ccb6c6d54f2ea02b9c57d4f6c54390a792e330cc637f4848f4463b1ff451'
def sha(b):return hashlib.sha256(b).hexdigest()
raw=(HERE/'Design-B.json').read_bytes()
assert sha(raw)==DESIGN
for k,h in json.loads(raw).items():assert sha((HERE/k).read_bytes())==h
first=runpy.run_path(str(HERE/'trial_a.py'))
H=first['X']
OWNER,ALIAS,MINT,PAIR,T=(H[key] for key in ('CREATOR','ALIAS','MINT','PAIR','T'))


class Fixture(H['Tape']):
    def arrive(self,kind):
        i,f=self.i,self.f
        if kind=='compatible_new_mark':self.prices(int(i.time())-119,mark=1.01)
        elif kind=='independent_and_issuer':
            self.prices(int(i.time()))
            self.emit(525,False)
            self.emit(529,False,OWNER,3)
        elif kind=='independent_and_alias':
            self.prices(int(i.time()))
            self.emit(525,False)
            self.emit(529,False,ALIAS,3)
        elif kind=='unpriced_then_matched':
            self.prices(int(i.time()))
        elif kind=='buy_after_sell':
            self.prices(int(i.time()))
            self.emit(520,True)
        elif kind=='after_buy':
            self.prices(int(i.time()))
            self.emit(521,False)
        else:
            return super().arrive(kind)
        f.notify()


def marks(f):
    result={}
    pool=f.pools.get(PAIR)
    if not pool:return result
    for k,t in pool.trades.items():
        if t is None:continue
        at=t['timestamp']
        rate=next(((s,f.sol[s]) for s in range(at,at-31,-1) if s in f.sol),None)
        price=next(((s,pool.quotes[s]) for s in (at,at-1,at+1,at-2,at+2) if s in pool.quotes),None)
        result[k]=rate,price
    return result


def capture(t):
    f=t.f
    history=f.pools[PAIR]
    return dict(feed=f,task=f.task,epoch=f.epochs.get(PAIR),pool=history,
                creator=t.i.signer,wall=t.i.wall_change,marks=marks(f),
                approved=f.approved.copy(),wanted=f.wanted.copy(),
                rows=deepcopy(history.trades),disputed=deepcopy(history.disputed))


def original_state(t,c):
    i=t.i
    f=t.f
    return deepcopy((asdict(c),t.metrics(c),i.starts,i.begin,i.issuer,i.left,i.elapsed,i.responses,
        t.store.sales,t.store.flags,i.waits,i.expiry,i.current_sale,i.initial,i.ends,
        f.until,f.resume,f.wanted,f.approved,f.status,f.sol,marks(f),
        [(p,h.trades,h.quotes,h.disputed) for p,h in f.pools.items()]))


def inspect(t,c,first):
    """Only classify. The original result, creator warning history and all clocks are read-only."""
    def stop(reason):return dict(label=reason)
    i,s,e,f=t.i,t.s,t.e,t.f
    rows=i.initial
    if not rows or i.returned!=0:return stop('not an immediate response')
    if len({x['attributes']['tx_from_address'] for x in rows})<10:return stop('not broad')
    at=T+first['wall']
    ages=[at-datetime.fromisoformat(x['attributes']['block_timestamp']).timestamp() for x in rows]
    if not all(120<a<=300 for a in ages):return stop('initial sample not all old')
    if 'timed out' in c.dev_status or not 0<i.elapsed<i.budget:return stop('outside original budget')
    if i.wall_change!=first['wall']:return stop('clock changed')
    if (not s._eligible(c) or not e.fresh(c.audit_at,i.time(),600)
            or c.mint!=MINT or c.pair!=PAIR or not c.creator):return stop('quote or audit invalid')
    if (f is not first['feed'] or s._feeds.get(t.client) is not f
            or f.epochs.get(PAIR) is not first['epoch'] or first['epoch'] is None
            or f.task is not first['task'] or f.task.done()
            or f.status!='streaming' or not f.active() or f.resume>i.monotonic()
            or f.pools.get(PAIR) is not first['pool'] or f.wanted!=first['wanted']
            or f.wanted.get(PAIR)!=MINT or f.approved!=first['approved']
            or not {(s.SOL,''),(s.PRICE,PAIR),(s.TRADES,PAIR)}<=f.approved):
        return stop('source not continuous')
    if (first['creator']!=i.signer or c.creator!=(i.signer or t.current.creator)
            or c.creator not in (OWNER,ALIAS)):
        return stop('issuer proof changed')
    if c.dev_dumps or c.dev_rugs:return stop('original warning protected')
    pool=f.pools[PAIR]
    if first['disputed'] or pool.disputed or any(v is None for v in pool.trades.values()):
        return stop('disputed fill')
    initial={r['id']:r for r in rows}
    if set(initial)!=set(first['rows']):return stop('initial unmatched raw row')
    if any(pool.trades.get(k)!=v for k,v in first['rows'].items()):return stop('lost or revised raw row')
    later=f.rows(c)
    indexed={r['id']:r for r in later}
    if len(indexed)!=len(later) or len(later)>300 or set(indexed)!=set(pool.trades):
        return stop('unmatched or expired row')
    if any(indexed.get(k)!=v for k,v in initial.items()):return stop('revised matched row')
    current=marks(f)
    if any(current.get(k)!=v for k,v in first['marks'].items()):return stop('changed pricing evidence')
    delta=set(indexed)-set(initial)
    if not delta:return stop('no matched addition')
    # Isolated evaluation only. No source switch. Filter a copy of any old
    # warning records and never write the result back to the issuer state.
    def prior(owner):
        return {k:v for k,v in t.store.sales.get((MINT,owner,'Shrine'),{}).items()
                if 0<=i.time()-v[0]<=e.WINDOW}
    alias=t.current.creator if t.current.creator!=c.creator else ''
    sales=prior(c.creator)
    fee=prior(alias) if alias else None
    event,detail=e._tape(later,MINT,c.creator,set(),i.time(),sales,pool=PAIR,quote=c.quote_mint,
                         source='Shrine',alias=alias,alias_sales=fee)
    if event.get('dev_dumps') or (alias and e._sale_expiry(fee)):
        return stop('new warning in later snapshot')
    if any(indexed[k]['attributes']['tx_from_address'] in (c.creator,alias) for k in delta):
        return stop('additional issuer activity')
    if not event.get('flow_at'):return stop('no valid later flow')
    # Never return the synthetic candidate. This is only a proof predicate.
    passed=e.recent_sale(replace(c,**event),i.time())
    return dict(label='late matched rows',fills=len(delta),would_meet_sale_test=passed)


def exercise(case):
    a=Fixture(case,'base')
    b=Fixture(case,'base')
    if case.get('unpriced'):
        for t in (a,b):
            ts=t.i.elapsed
            t.i.elapsed=0
            t.emit(500,False)
            t.i.elapsed=ts
    captured=capture(b)
    original=a.evaluate()
    c=b.evaluate()
    # For the same-tick scheduling control defer the synthetic event until
    # after the one observation and never take a replacement observation.
    first=original_state(b,c)
    assert first==original_state(a,original)
    result=inspect(b,c,captured)
    assert first==original_state(b,c) and b.i.issuer==1 and b.i.starts<=1
    if case.get('after_finish'):
        assert b.i.elapsed==.75
        b.arrive('sell')
        assert len(b.f.pools[PAIR].trades)==11
    return result


def challenge():
    extra=dict(
        after_finish=dict(events=[],issuer=.75,after_finish=True),
        at_finish=dict(events=[(.75,'sell')],issuer=.75),
        late_alias_and_sale=dict(alias=True,events=[(.5,'independent_and_alias')]),
        late_owner_and_sale=dict(events=[(.5,'independent_and_issuer')]),
        already_seen_trade_new_mark=dict(events=[(.5,'unpriced_then_matched')],unpriced=True),
        compatible_mark=dict(phase=.25,age=120,initial_mark_age=2,events=[(.1,'compatible_new_mark'),(.5,'sell')]),
        expired_audit=dict(age_audit=600),
        matched_after_buy=dict(events=[(.25,'buy'),(.75,'after_buy')]),
        matched_before_buy=dict(events=[(.25,'sell'),(.75,'buy_after_sell')]),
        warning_from_new_alias_split=dict(alias=True,past=[(ALIAS,'Shrine',120,200)],
                                         events=[(.5,'independent_and_alias')]),
        no_wait=dict(issuer=0),
        genuine_no_trade=dict(events=[]),
        stale_mark_on_exit=dict(issuer=1.5,age_quote=119),
        cutoff_equal=dict(elapsed=6,issuer=1),
    )
    samples={**first['cases'](),**extra}
    rows={name:exercise(c) for name,c in samples.items()}
    assert rows['after_finish']['label']=='no matched addition'
    assert rows['at_finish']['would_meet_sale_test']
    assert rows['compatible_mark']['label']=='changed pricing evidence'
    assert rows['already_seen_trade_new_mark']['label']=='initial unmatched raw row'
    for k in ('late_alias_and_sale','late_owner_and_sale','alias_sale','issuer_sale'):
        assert rows[k]['label']=='new warning in later snapshot',k
    for k in ('task','epoch','rotate','cooldown','expired','close','lost_ack','switch_creator',
              'bad','bad_usd','failed','expired_split','outlier','late_rate','no_mark','late_mark',
              'issuer_conflict','creator_evicted','expired_creator','direct_ineligible','ray_ineligible',
              'expired_audit','cutoff_equal','stale_mark_on_exit'):
        assert rows[k]['label']!='late matched rows',k
    assert not rows['stale_ten_then_buy']['would_meet_sale_test']
    assert rows['stale_ten_then_sale']['would_meet_sale_test']
    assert rows['matched_before_buy']==rows['matched_after_buy']
    return rows


def grid():
    rows=[]
    for n,age,duration,spent,kind in itertools.product(
        (9,10),(120,121,150,300),(0,.5,.75,1,2.7,3),(0,6),('buy','sell')):
        case=dict(n=n,age=age,issuer=duration,elapsed=spent,events=[(.75,kind)])
        observed=exercise(case)
        target=n==10 and age in (121,150) and .75<=duration<min(2.7,7-spent)
        assert (observed['label']=='late matched rows')==target,(case,observed)
        if target:assert observed['would_meet_sale_test']==(kind=='sell')
        rows.append(dict(n=n,age=age,verification=duration,already_spent=spent,event=kind,**observed))
    return rows


if __name__=='__main__':
    assert sys.argv[1:] in ([],['--record'])
    controls=challenge()
    points=grid()
    kept=[r for r in points if r['label']=='late matched rows']
    output=dict(design=DESIGN,observer=sha(Path(__file__).read_bytes()),
         scope='Two instants in simulated memory only. No changed review, issuer budget or approval.',
         paired_challenges=controls,grid=points,grid_matchable=len(kept),
         grid_sale_predicate=sum(r['would_meet_sale_test'] for r in kept))
    H['save']('Passive-B.json',H['canon'](output),bool(sys.argv[1:]))
    print('Controls / grid / observable / meeting sale test',
          len(controls),len(points),len(kept),output['grid_sale_predicate'])
