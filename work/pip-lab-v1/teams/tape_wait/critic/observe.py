"""B only. Compare a single endpoint in memory. No waits, polling, requests or ballots."""
import copy
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
import hashlib,json,runpy,sys
from pathlib import Path
from types import SimpleNamespace as Box

assert sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and __debug__
HERE=Path(__file__).resolve().parent
def sha(b):return hashlib.sha256(b).hexdigest()
pins={'check.py':'d9ed4de4c5b89396149134a8f2aa2cad8005cd0fcbaac69d653df33ad51cab82',
      'Cases.json':'8f9a1a99cbc1c889696be8c748ff3f3475f725b25b942e404f3776838f8f668f',
      'Observer-plan.md':'4a075af29d119083a5da61ae8d1979486c46e282d299db94cb4cb4c334c9d23a'}
for name,h in pins.items():assert sha((HERE/name).read_bytes())==h
path=HERE/'Observer.json'
expected=json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else None
checker=sha(Path(__file__).read_bytes())
# Reuse A's sealed AST loader with its network and file guards. Do not run A.
a=runpy.run_path(str(HERE/'check.py'))
S,O,E,clock,T,key,sig,M,P,Q,I,F,Tasks,finish=[a[n] for n in
    'S O E clock T key sig M P Q I F Tasks finish'.split()]


def clock_basis(feed,rows):
    # Match the actual selected rate and pool quote, even for identical outputs.
    marks=feed.pools[P].quotes
    out={}
    for r in rows:
        t=int(datetime.fromisoformat(r['attributes']['block_timestamp']).timestamp())
        rate=next((k,feed.sol[k]) for k in range(t,t-31,-1) if k in feed.sol)
        mark=next((k,marks[k]) for k in (t,t-1,t+1,t-2,t+2) if k in marks)
        out[r['id']]=(rate,mark)
    return out


def paired(tag):
    client=object()
    start=T+.125 if tag=='same_rows_new_mark' else T
    spent=5 if tag in ('at_deadline','just_before') else 0
    duration={'at_deadline':2,'just_before':1.999,'edge_120':1,'expired_120':1.001}.get(tag,.75)
    clock.t=start
    qtime=T-120 if tag=='quote_expired' else T
    c=E['Candidate'](M,'X',1,qtime,pair=P,quote_mint=Q,creator=F,dex_id='pumpswap',
                     audit_at=T-600 if tag=='audit_expired' else T,
                     mint_disabled=True,freeze_disabled=True,contract_safe=True)
    origin=Box(scope=(M,P,Q,F),signer=I)
    O['_states'][client]=Box(origins={origin.scope:(1000.5 if tag=='origin_expired' else 1500.,origin)})
    E['_states'][client]=E['_State']()
    report=dict(creator=F,mint=M)
    ops=Tasks(clock,spent,{})
    S['asyncio']=E['asyncio']=ops
    S['watch_pools'](client,[c])
    feed=S['_feeds'][client]
    feed.pools[P]=S['_Pool'](M)
    required={(S['PRICE'],P),(S['TRADES'],P),(S['SOL'],'')}
    feed.approved=set(required)
    feed.task=Box(done=lambda:False)
    feed.until=clock.monotonic()+61
    feed.status='streaming'
    epoch,task=feed.epochs[P],feed.task
    def pricing(at,price=1,rate=True):
        feed.event('token_update',dict(pool=P,time=at,quote=Q,mint=M,price=price))
        if rate:feed.event('sol_price',dict(time=at,priceUSD=125))
    def event(at,n,seller=None,value=25):
        size=Decimal(value)/125
        feed.event('trade',dict(pool=P,timestamp=at,signature=sig(n),wallet=seller or key(n+30),
                                is_buy=seller is None,mint=M,quote=Q,protocol='PUMPSWAP',
                                quote_amount=size,token_amount=size))
    old=T-120 if tag=='same_rows_new_mark' else T-150
    clock.t=old
    pricing(old-2 if tag=='same_rows_new_mark' else old)
    initial_seller=F if tag=='alias_split' else I
    event(old,0,initial_seller,125)
    for j in range(1,10):event(old,j)
    clock.t=start
    if tag=='late_price_only':event(T-1,21,key(81))
    initial=feed.rows(c)
    initial_basis=clock_basis(feed,initial)
    total_initial=len(feed.pools[P].trades)
    assert len(initial)==10
    assert all(start+spent-datetime.fromisoformat(x['attributes']['block_timestamp']).timestamp()>120
               for x in initial)
    assert O['resolved_creator'](client,c,report)==I
    state={}
    # Use the unchanged immediate fallback. No await except the ordinary
    # original path, whose synthetic calls all complete synchronously.
    E['shrine_fallback']=S['fallback']
    async def reviewer(owner,original,report,*,current_sale,sale_until,warnings):
        assert original.creator==I and original.flow_at is None and not current_sale
        assert not original.dev_dumps and not original.dev_rugs
        assert clock.t==start+spent
        assert ops.spans==[7,min(2.7,7-spent),8.5-spent]
        state.update(received=clock.t,reviewed_at=clock.t)
        clock.t=start+spent+.25
        # Already arriving packets. Time and delivery are fixture values.
        if tag=='same_rows_new_mark':pricing(T-119,Decimal('1.10'),rate=False)
        at=(T-119 if tag in ('edge_120','expired_120') else T-1 if tag in ('late_price_only','earlier_block')
            else int(clock.t))
        if tag!='no_change':
            pricing(at)
            if tag!='late_price_only':event(at,21,None if tag=='new_buy' else key(81))
        if tag in ('issuer_split','alias_split'):event(at,22,initial_seller,125)
        if tag=='lost_ack':feed.approved.remove((S['TRADES'],P))
        if tag=='paused':feed.resume=clock.monotonic()+30
        if tag=='new_task':feed.task=Box(done=lambda:False)
        if tag=='readded':feed.stage({});feed.stage({P:M})
        if tag=='conflict':event(at,0,key(91))
        if tag=='source_off':feed.status='cooldown'
        clock.t=start+spent+duration
        if tag=='review_failed':raise TimeoutError
        state['success']=True
        # Synthetic successful prior review, bound to its original evidence.
        return replace(original,dev_at=state['reviewed_at'],dev_prior_launches=1,dev_rugs=0,dev_dumps=0)
    E['observe_launch']=reviewer
    pending=Box(take=lambda *_:Box(done=lambda:True))
    result=finish(E['enrich'](client,c,report,P,pending))
    immutable=copy.deepcopy(result)
    assert result.sale_at is None and result.flow_at is None
    # Snapshot what an endpoint read must never touch.
    def control():
        p=feed.pools.get(P)
        cache=E['_states'][client]
        return copy.deepcopy((feed.status,feed.approved,feed.until,feed.resume,feed.sol,
            (p.trades,p.disputed,p.quotes) if p else None,feed.wanted,cache.sales,cache.flags,
            id(feed.task),id(feed.epochs.get(P)),ops.spans,clock.t))
    before=control()
    def read_once():
        if not state.get('success'):return {'status':'review_failed'}
        if clock.t>=start+spent+min(2.7,7-spent):return {'status':'deadline'}
        if (feed.task is not task or feed.epochs.get(P) is not epoch or task.done()
                or feed.status!='streaming' or not feed.active() or not required<=feed.approved
                or feed.wanted.get(P)!=M or feed.resume>clock.monotonic()):
            return {'status':'inactive_or_changed_source'}
        if not S['_eligible'](c) or not O['_eligible'](result):
            return {'status':'quote_or_audit_expiry'}
        if O['resolved_creator'](client,result,report)!=I or result.creator!=I or report['creator']!=F:
            return {'status':'authority_change'}
        now=feed.rows(c)  # Only read of the endpoint itself.
        old_map={row['id']:row for row in initial}
        current={row['id']:row for row in now}
        normalized=all(current.get(k)==r for k,r in old_map.items())
        basis=clock_basis(feed,now)
        same=all(basis.get(k)==r for k,r in initial_basis.items())
        additional=[r for r in now if r['id'] not in old_map and
                    0<=clock.t-datetime.fromisoformat(r['attributes']['block_timestamp']).timestamp()<=120]
        if total_initial!=len(initial):return {'status':'unmatched_initial','raw_growth':len(feed.pools[P].trades)-total_initial,
                                               'priced_growth':len(now)-len(initial)}
        if not normalized or not same:
            return {'status':'old_evidence_changed','same_normalized':normalized,'same_price_provenance':same}
        # Private scratch totals only. Never store them in the scanner or
        # use them to grant clearance, re-evaluate a vote, or replace a row.
        primary,alias={},{}
        E['_tape'](now,M,I,set(),clock.time(),primary,pool=P,quote=Q,source='Shrine',alias=F,alias_sales=alias)
        return dict(status='measured',newly_matched_fresh=len(additional),
            warning_now=bool(E['_sale_expiry'](primary) or E['_sale_expiry'](alias)),
            block_not_after_initial=sum(datetime.fromisoformat(r['attributes']['block_timestamp']).timestamp()
                                        <=state['received'] for r in additional))
    measured=read_once()
    assert control()==before and immutable==result
    assert result.sale_at is None and result.dev_dumps in (0,None)
    del S['_feeds'][client],E['_states'][client],O['_states'][client]
    return measured


def main():
    groups={'measured':'new_buy new_sell earlier_block issuer_split alias_split no_change edge_120 expired_120 just_before',
            'review_failed':'review_failed','deadline':'at_deadline','old_evidence_changed':'same_rows_new_mark conflict',
            'authority_change':'origin_expired','unmatched_initial':'late_price_only',
            'quote_or_audit_expiry':'quote_expired audit_expired',
            'inactive_or_changed_source':'new_task readded lost_ack paused source_off'}
    cases={}
    for status,names in groups.items():
        for name in names.split():
            cases[name]=paired(name)
            assert cases[name]['status']==status,name
    for name in ('new_buy','new_sell','earlier_block','edge_120','just_before'):
        assert cases[name]['newly_matched_fresh']==1
    for name in ('issuer_split','alias_split'):
        assert cases[name]['newly_matched_fresh']==2 and cases[name]['warning_now']
    assert cases['earlier_block']['block_not_after_initial']==cases['new_sell']['block_not_after_initial']==1
    assert cases['expired_120']['newly_matched_fresh']==cases['no_change']['newly_matched_fresh']==0
    assert cases['late_price_only']['raw_growth']==0 and cases['late_price_only']['priced_growth']==1
    assert cases['same_rows_new_mark']['same_normalized'] and not cases['same_rows_new_mark']['same_price_provenance']
    return dict(cases=cases,pins=pins,script=checker,immutable=True,real_requests=0,added_wait=0,
        scope='Synthetic endpoint comparison after unchanged immediate return. No ballot or actual creator verification.')


if __name__=='__main__':
    result=main()
    if sys.argv[1:]==['--print'] and expected is None:
        print(json.dumps(result,indent=2,sort_keys=True))
    else:
        assert len(sys.argv)==1 and result==expected
        print('PASS',len(result['cases']))
