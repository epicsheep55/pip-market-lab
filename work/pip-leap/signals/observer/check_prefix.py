"""Synthetic-only prefix and raw-price verification. No data files are opened."""
from copy import deepcopy
from fractions import Fraction as F
import json
import observer as o
from fixture import frame
import prefix_audit as p

passed=[]
def check(name,value):
    if not value:raise AssertionError(name)
    passed.append(name)

def rejects(name,fn):
    try:fn()
    except o.Invalid:passed.append(name)
    else:raise AssertionError(name)

def sample(n):
    return dict(schema=p.SCHEMA,n=n,as_of=p.deadline(n-1)+1 if n else o.TS(0)-21000,
                entries=[None]*n,exits=[None]*n)

def fill(doc,i):
    doc['entries'][i]=frame(i,'entry')
    doc['exits'][i]=frame(i,'exit')

def arm(ledger,kind='10vs9',slot=0,team='G0'):
    return next(a for a in ledger['arms'] if a['slot']==slot and a['team']==team and a['arm']==kind)

def test():
    blank=sample(0)
    zero=p.audit(blank)
    check('0 has no missed rows',zero['coverage']['elapsed_team_slots']==0
          and zero['coverage']['future_slots']==60 and not zero['ledger']['arms'])
    before=p.audit(dict(blank,as_of=p.deadline(0)))
    check('inclusive final receipt stays pending',before['coverage']['pending_slots']==1
          and before['coverage']['future_slots']==59 and not before['coverage']['elapsed_unpriced_starts'])
    for n in range(61):
        check('fixed cutoff '+str(n),p.boundary(sample(n))[0]==n)
    one=sample(1)
    fill(one,0)
    rejects('early closure',lambda:p.audit(dict(one,as_of=p.deadline(0))))
    rejects('bool n',lambda:p.audit(dict(one,n=True)))
    rejects('unobserved null padding',lambda:p.audit(dict(one,entries=one['entries']+[None])))
    rejects('stale length',lambda:p.audit(dict(one,as_of=p.deadline(1)+1)))
    rejects('beyond fixed grid',lambda:p.audit(sample(61)))
    r=p.audit(o.loads(o.encode(one)))
    a=arm(r['ledger'])
    check('explicit checkpoint',r['checkpoint']['n']==1 and r['declared_verified'] is None)
    check('one elapsed slot',r['coverage']['primary_priced']==9 and r['coverage']['future_slots']==59)
    check('interim bootstrap withheld','withheld' in r['bootstrap']['status'])
    check('no assumed seed',arm(r['ledger'],'draw')['status']=='unknown_draw')
    check('raw exact entry',a['focal_key'][2]=='FX00AQ' and a['reference_keys'][0][2]=='FX00EQ')
    check('raw focal and control',a['focal']['net']=='399/500' and a['control']['net']=='-1/5')
    check('raw relative gross',a['paired']['gross']=='1' and a['paired']['net']=='499/500'
          and a['paired']['stress']=='199/200' and a['paired']['drift']=='100/99')
    check('highest score separate',arm(r['ledger'],'cash')['focal_key'][2]=='FX00DQ'
          and arm(r['ledger'],'rank')['paired']['net']=='-499/250')
    check('log tie and alternate control',arm(r['ledger'],'nearest')['paired']['net']=='1497/500')
    check('cash reference zero',all(v=='0' for v in arm(r['ledger'],'score10')['control'].values()))
    check('cash headroom',r['ledger']['aggregates']['score10']['common_sale_breakeven_pct']=='100/101')
    check('registered declaration replay',p.audit(dict(one,declared=r['ledger']))['declared_verified'])
    claim=deepcopy(r['ledger'])
    claim['arms'].reverse()
    check('claim ordering irrelevant',p.verify(r['ledger'],claim))
    keychange=deepcopy(claim)
    keychange['legs'].append(keychange['legs'][0])
    rejects('duplicate declared leg',lambda:p.verify(r['ledger'],keychange))
    for field,edit in (
        ('initial ask',lambda x:x['legs'][0]['entry'].update(ask='100.001')),
        ('mark timestamp',lambda x:x['legs'][0]['exit'].update(stamp=0)),
        ('missing declared arm',lambda x:x['arms'].pop()),
        ('raw unrounded change',lambda x:x['legs'][0]['terms'].update(net='-119800001/100000000')),
        ('substituted control',lambda x:arm(x)['reference_keys'][0].__setitem__(2,'OTHERQ')),
        ('paired stress',lambda x:arm(x)['paired'].update(stress='1001/1000')),
        ('false missing status',lambda x:arm(x).update(status='missing_peer')),
        ('fictitious headroom',lambda x:x['aggregates']['cash'].update(common_sale_breakeven_pct='1'))):
        corrupt=deepcopy(claim)
        edit(corrupt)
        rejects(field,lambda:p.verify(r['ledger'],corrupt))
    # Shift both stored arm returns and all additive terms consistently.
    manipulated=deepcopy(claim)
    m=arm(manipulated)
    for name in ('focal','control'):
        z=m[name]
        for field,incr in [('drift',1),('gross',1),('net',F(998,1000)),('allowance',F(2,1000)),
                           ('stress',F(995,1000)),('stress_allowance',F(5,1000))]:
            z[field]=str(F(z[field])+incr)
    check('coordinated fraud preserves every paired value',all(
          F(m['focal'][k])-F(m['control'][k])==F(m['paired'][k]) for k in p.COLUMNS))
    rejects('raw prices defeat coordinated fraud',lambda:p.audit(dict(one,declared=manipulated)))
    drift=deepcopy(claim)
    for term in ('focal','paired'):
        for col in ('drift','spread_effect'):
            arm(drift,'cash')[term][col]=str(1+F(arm(drift,'cash')[term][col]))
    rejects('offsetting spread and drift rejected',lambda:p.verify(r['ledger'],drift))
    tiny=p.prices(F('0.00000099'),F('0.00000101'),F('0.00000102'))
    check('decimal tick scaling',tiny==p.prices(F(99),F(101),F(102)) and
          tiny['drift']==F(100,33) and tiny['net']==F(398,505))
    check('bid drift differs from midpoint',tiny['drift']!=3)
    # Same ask-based return, different entry bids.
    w1=p.prices(F(99),F(100),F(99))
    w2=p.prices(F(98),F(100),F(99))
    check('gross equality does not imply drift equality',w1['gross']==w2['gross']==-1
          and w1['drift']-w2['drift']==F(-100,98))
    y=p.prices(F(199),F(200),F(198))
    x=p.prices(F(99),F(100),F(101))
    check('two-leg exact decomposition',x['net']-y['net']==F('1.996')
          and x['allowance']-y['allowance']==F('.004') and x['stress']-y['stress']==F('1.99'))
    family=p.mean_terms([p.prices(F(99),F(100),F(102)),p.prices(F(299),F(300),F(294))])
    check('average returns not prices',family['net']==F('-.2'))
    gap=sample(3)
    for i in range(3):fill(gap,i)
    gap['entries'][0]=None
    gap['exits'][1]=None
    group=gap['entries'][2]['teams']['G0']
    group['rows']=[v for v in group['rows'] if v['yes']!=9]
    result=p.audit(gap)
    c=result['coverage']
    check('closed vs not yet observed',c['elapsed_team_slots']==27 and
          c['not_yet_closed_team_slots']==513 and c['elapsed_unpriced_starts']==2)
    check('planned waterfall',(c['primary_offers'],c['primary_qualified'],c['primary_priced'],
         c['priced_starts'])==(18,17,8,1))
    check('no comparator does not erase known leg',arm(result['ledger'],slot=2)['status']=='no_peer'
          and arm(result['ledger'],slot=2)['focal']['net']=='399/500')
    check('empty fixed half excluded',result['ledger']['aggregates']['10vs9']['last_half'] is None)
    # Extend a closed prefix. The same digest covers missing records, not only prices.
    larger=sample(4)
    for k in ('entries','exits'):larger[k][:3]=gap[k]
    fill(larger,3)
    larger['previous']=result['checkpoint']
    extended=p.audit(larger)
    check('checkpointed extension',extended['previous_verified'] and
          extended['ledger']['arms'][:270]==result['ledger']['arms'])
    for label,change in (
        ('retroactive mark',lambda d:d['exits'].__setitem__(1,frame(1,'exit'))),
        ('prior bid changed',lambda d:d['exits'][2]['teams']['G2']['rows'][0].update(bid='100.1')),
        ('changed winner',lambda d:d['entries'][2]['teams']['G1']['rows'][0].update(turnover='200')),
        ('bootstrap seed change',lambda d:d.update(bootstrap_seed=1))):
        changed=deepcopy(larger)
        change(changed)
        rejects(label,lambda:p.audit(changed))
    def change(mutate):
        f=deepcopy(one)
        mutate(f['entries'][0]['teams']['G0']['rows'],f['exits'][0]['teams']['G0']['rows'])
        return p.audit(f)['ledger']
    partial=arm(change(lambda a,b:b[4].update(stamp=o.TS(0)+899999)))
    check('partial endpoint',partial['status']=='missing_peer' and partial['control'] is None
          and partial['paired'] is None and partial['focal']['net']=='399/500')
    alt=change(lambda a,b:b.append(dict(b[0],base='FX00',quote='AQ',bid='79')))
    check('duplicate alternate split',arm(alt)['status']=='missing_focal'
          and arm(alt)['control']['net']=='-1/5' and arm(alt,'cash')['status']=='priced')
    shifted=arm(change(lambda a,b:b[4].update(quote='R',symbol='FX00ER')))
    check('no rotating quote',shifted['status']=='missing_peer')
    def corrupt_role(a,b):
        a[0]['votes'][0][1]='NO'
        a[0]['votes'][11][1]='YES'
    check('mandatory role metadata',arm(change(corrupt_role))['status']=='invalid_entry')
    late=deepcopy(one)
    late['exits'][0]['receipt']=p.deadline(0)+1
    check('late receipt',arm(p.audit(late)['ledger'])['status']=='missing_both')
    # The half split is fixed even when a whole half of the elapsed starts is missing.
    half=sample(31)
    for i in range(1,30):
        fill(half,i)
        for phase in ('entries','exits'):
            half[phase][i]['teams']={'G0':half[phase][i]['teams']['G0']}
    h=p.audit(half)
    h1,h2=h['coverage']['halves']
    check('prefix 31 split',h1['priced']==29 and h1['elapsed_unpriced']==1 and
          h2['priced']==0 and h2['elapsed_unpriced']==1 and h2['future']==29)
    check('prefix 31 mean',h['ledger']['aggregates']['10vs9']['last_half'] is None)
    final=sample(60)
    fill(final,59)
    closed=p.audit(final)
    check('all 60 elapsed',closed['coverage']['elapsed_unpriced_starts']==59
          and closed['coverage']['not_yet_closed_team_slots']==0
          and len(closed['ledger']['decisions'])==540)
    check('seed absent after all slots',closed['bootstrap']['status'].startswith('unspecified'))
    print('Passed',len(passed),'synthetic checks. Tested all 61 elapsed-prefix boundaries.')
    print('Gap fixture: 27 elapsed team slots, 18 offers, 17 selected, 8 priced, 513 not closed.')
    print('Raw arm and paired recomputation rejected coordinated changes preserving every paired term.')

if __name__=='__main__':test()
