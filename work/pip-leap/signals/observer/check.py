"""One offline verification pass. Only generated neutral records are used."""
from copy import deepcopy
from itertools import permutations
from fractions import Fraction as F
import json
import observer as o
from fixture import attach,fixture,frame,votes

tests=[]
def ok(name,condition):
    if not condition:raise AssertionError(name)
    tests.append(name)

def invalid(name,fn):
    try:fn()
    except o.Invalid:tests.append(name)
    else:raise AssertionError(name)

def run():
    doc=fixture()
    # Exercise the neutral JSON boundary, not an application adapter.
    d=o.loads(o.encode(doc))
    invalid('duplicate JSON fields',lambda:o.loads('{"a":1,"a":2}'))
    invalid('nonfinite literal',lambda:o.loads('{"a":NaN}'))
    invalid('noncanonical float',lambda:o.loads('{"a":0.5}'))
    for x in ('NaN','Infinity',True,False,None,'0','-0.01',10):
        invalid('bad price '+repr(x),lambda:o.num(x))
    report=o.audit(d)
    h=report['summary']
    boot=report['bootstrap']
    ok('serializable report',len(json.dumps(report,default=o.output,allow_nan=False))>0)
    ok('540 complete pairs',h['team_slots']==h['primary_offers']==h['primary_qualified']==h['primary_priced']==540)
    ok('18 distinct bases',len(h['comparisons']['primary']['focal_bases'])==18)
    ok('entry and resale boundaries',h['practical']['known_minimum']==432
       and h['practical']['entry_floor_clears']==324 and h['practical']['resale_floor_clears']==108)
    ok('known practical frequencies',h['practical']['entry_minimum_frequency']['equal_start_fraction']==F(3,4)
       and h['practical']['resale_minimum_frequency']['equal_start_fraction']==F(1,4))
    ok('cash counts',h['practical']['leader']==dict(priced=540,positive=0,ties=0))
    first=report['records'][0]
    v=first['values']
    ok('different nearest lexical tie',first['control'][2]=='FX00EQ' and first['nearest'][2]=='FX00BQ')
    ok('paired exact gross stress',v['primary']==F('0.998') and v['primary_stress']==F('0.995')
       and v['primary_gross']==1 and v['primary_bid']==F(100,99))
    ok('nearest edge',v['nearest']==F('2.994'))
    ok('rank pool and score controls',v['leader']==F('-1.198') and v['exact11']==F('2.794')
       and v['exact12']==v['leader'] and v['rank']==v['rank_multi']==F('-1.996'))
    ok('cleared pool includes entire six',v['family']==-7*F(998,1000)/6)
    ok('known cash and bid diagnostics',v['leader_gross']==-1 and v['leader_stress']==F('-1.495')
       and v['leader_bid']==0)
    ok('recorded lexical draws',all(sorted(r['cleared_pool'],key=lambda x:x[2])[r['draw_index']]==r['draw']
       for r in report['records']))
    ok('uniform benchmark explicit seed',0<h['practical']['self_draws']<540)
    ok('all measured self picks tie',all(r['values']['draw']==0 for r in report['records'] if r['self_draw']))
    for b in (3,6):
        rb=boot[str(b)]['comparisons']['primary']
        ok('constant paired difference block '+str(b),rb['nonempty']==10000 and
           all(abs(x-.998)<1e-12 for x in rb['central95']))
        ok('stress blocks preserve sign '+str(b),all(abs(x-.995)<1e-12 for x in
           boot[str(b)]['comparisons']['primary_stress']['central95']))
    ok('no invented resampling seed',o.bootstrap({},0,None)['status'].startswith('unspecified'))
    ok('coverage gates',o.gate(20,10,9900) and not o.gate(19,10,9900)
        and not o.gate(20,9,9900) and not o.gate(20,10,9899))
    tiny=[None]*60
    for i,n in ((58,1),(0,3),(2,7),(3,9)):tiny[i]=n
    tb=o.blocks(tiny,3)
    ok('circular wrap',o.wrap(58,6)==(58,59,0,1,2,3) and tb[58]==(4,2)
       and o.blocks(tiny,6)[58]==(20,4))
    ok('repeated blocks preserved',o.draw_mean(tb,[58,58,0]+17*[10])==3)
    ok('empty draw',o.draw_mean(tb,[10]*20) is None)
    halves=o.stability([None]*2+[2]*28+[-1]*30)
    ok('scheduled halves',halves['first_half']==2 and halves['last_half']==-1
       and halves['mean']==F(13,29) and halves['without_best']==F(24,57))
    ok('slot weighting',o.avg([o.avg([3,-1]),o.avg([-1]),None])==0)
    # One missing pre-snapshot, one missing 9, one missing post-snapshot, one missing control mark.
    a=deepcopy(doc['entries'])
    z=deepcopy(doc['exits'])
    a[0]=None
    a[1]['teams']['G0']['rows']=[x for x in a[1]['teams']['G0']['rows'] if x['yes']!=9]
    z[2]=None
    z[3]['teams']['G0']['rows'].pop(4)
    frozen=o.freeze(a)
    rr=o.evaluate(frozen,z)
    c,_=o.summarize(rr)
    ok('waterfall', (c['primary_offers'],c['primary_qualified'],c['primary_priced'],
       c['comparisons']['primary']['priced_starts'])==(531,530,520,58))
    ok('missingness counts',c['primary_reasons']==dict(invalid_entry=9,no_nine=1,
       missing_both=9,missing_nine=1,priced=520))
    ok('unspecified phrase suppresses multi-draw',rr[9]['draw_mode']=='key-unavailable'
        and rr[9]['values']['draw'] is None and rr[9]['values']['rank'] is not None)
    # Reversing outcome prices and deleting marks cannot rewrite a decision.
    fixed=o.freeze(doc['entries'],doc['draw'])
    altered=deepcopy(doc['exits'])
    for p in altered:
        for g in p['teams'].values():
            for r in g['rows']:r['bid']='1'
            g['rows'].pop(0)
    rr=o.evaluate(fixed,altered)
    names=('original_keys','focal','leader','control','nearest','passing_pool','cleared_pool','draw')
    ok('frozen membership across 540 perturbations',all(r[k]==s[k]
       for r,s in zip(report['records'],rr) for k in names))
    ok('no runner-up',all(r['values']['primary'] is None for r in rr))
    # Perturb one team or one packet and test each independent failure mode.
    t=o.TS(0)
    def trial(change=None,config=None):
        e,x=frame(0,'entry'),frame(0,'exit')
        if change:change(e,x,e['teams']['G0']['rows'],x['teams']['G0']['rows'])
        f=o.freeze([e]+[None]*59,config)
        marks,errs=o.followup(x,0,set(f.entry_ids))
        return [o.score(p,marks,errs.get(p.team,[])) for p in f.plans[:2]]
    def case(change=None,config=None):return trial(change,config)[0]
    def changebook(update):
        return case(lambda e,x,a,b:a[0].update(update))
    for field,bad in [('yes',True),('yes','10'),('yes',11),('wait',1),('flag','true'),
                      ('flag',False),('vetoes',['RISK']),('ask','99'),('bid','-1'),
                      ('stamp',t-120001),('stamp',t-9999),('until',t),('team','G1')]:
        r=changebook({field:bad})
        ok('invalid entry '+field+str(bad),r['primary_status']=='invalid_entry')
    ok('oldest market stamp allowed',changebook({'stamp':t-120000})['primary_status']=='priced')
    odd=case(lambda e,x,a,b:a[0]['votes'].__setitem__(1,['RISK','YES']))
    ok('duplicate participant',odd['primary_status']=='invalid_entry')
    ok('entry conflict',case(lambda e,x,a,b:a.append(dict(a[0],ask='101')))['primary_status']=='invalid_entry')
    for role in ('RISK','LIQUIDITY'):
        r=case(lambda e,x,a,b:attach(a[0],votes(11,{role:'NO'})))
        ok(role+' veto survives ten',r['primary_status']=='no_ten' and r['entry_error'] is None)
    ok('pending excludes ten',case(lambda e,x,a,b:attach(a[0],
           votes(10,{'R9':'WAIT'})))['primary_status']=='no_ten')
    ok('stale provider mode',case(lambda e,x,a,b:e.update(mode='offline'))['primary_status']=='invalid_entry')
    ok('missing ready',case(lambda e,x,a,b:e.update(ready=False))['primary_status']=='invalid_entry')
    ok('late entry',case(lambda e,x,a,b:e.update(receipt=t))['primary_status']=='invalid_entry')
    ok('too early',case(lambda e,x,a,b:e.update(receipt=t-20001))['primary_status']=='invalid_entry')
    ok('not first',case(lambda e,x,a,b:x.update(first=False))['primary_status']=='missing_both')
    ok('unsaved mark',case(lambda e,x,a,b:x.update(saved=False))['primary_status']=='missing_both')
    repeated=frame(1,'entry')
    repeated['id']='E0'
    lock=o.freeze([frame(0,'entry'),repeated]+[None]*58)
    ok('new clocks cannot repair copied ID',lock.plans[9].err=='invalid or repeated packet ID')
    ok('replayed packet ID',case(lambda e,x,a,b:x.update(id=e['id']))['primary_status']=='missing_both')
    def oldest_receipt(e,x,a,b):
        e['receipt']=t-20000
        for g in e['teams'].values():
            for r in g['rows']:r.update(stamp=t-120000)
    ok('oldest allowed entry and receipt',case(oldest_receipt)['primary_status']=='priced')
    ok('frozen market clock',case(lambda e,x,a,b:b[0].update(stamp=t-12000))['primary_status']=='missing_ten')
    ok('fresh flat valid',case(lambda e,x,a,b:b[0].update(bid='99',ask='100'))['primary_status']=='priced')
    for delay in (899999,900000,1080000,1080001):
        def endpoint(e,x,a,b):
            x['receipt']=t+delay
            for r in b:r.update(stamp=t+delay,until=t+delay+1)
        r=case(endpoint)
        ok('receipt boundary '+str(delay),(r['primary_status']=='priced')==(900000<=delay<=1080000))
    for label,updates in [('rotated',dict(quote='R',symbol='FX00AR')),
                          ('other venue',dict(venue='NEW')),('wrong team',dict(team='G1')),
                          ('expired',dict(until=t+1020000)),('future',dict(stamp=t+1020001)),
                          ('stale',dict(stamp=t+899999)),('locked',dict(ask='101'))]:
        r=case(lambda e,x,a,b:b[0].update(updates))
        ok('bad mark '+label,r['primary_status']=='missing_ten' and r['values']['leader'] is not None)
    def fault(e,x,a,b):x['teams']['G0']['fault']=True
    r,s=trial(fault)
    ok('team isolation',r['primary_status']=='missing_both' and s['primary_status']=='priced')
    r=case(lambda e,x,a,b:b.append(dict(b[0],bid='100')))
    ok('conflicting follow-up',r['primary_status']=='missing_ten' and r['values']['leader'] is not None)
    # FX00A + Q and FX00 + AQ both spell FX00AQ. Pre-filtering invalid rows
    # or retaining the last duplicate must never recover a disputed price.
    for labels in ('AB','AC','ABD'):
        for order in permutations(labels):
            def disputed(e,x,a,b):
                original=b[0]
                copies={'A':original,
                        'B':dict(original,base='FX00',quote='AQ',bid='79'),
                        'C':dict(original,base='BAD',quote='AQ',bid='78'),
                        'D':dict(original,bid='80')}
                b[:1]=[copies[k] for k in order]
            r,s=trial(disputed)
            ok('symbol quarantine '+''.join(order),
               r['exit_errors']==['duplicate FX00AQ'] and r['unavailable']==(r['focal'],)
               and r['primary_status']=='missing_ten' and r['values']['primary'] is None
               and r['values']['nearest'] is None and r['values']['rank'] is None
               and r['values']['family'] is None and r['values']['leader']==v['leader']
               and r['values']['exact11']==v['exact11'] and s['primary_status']=='priced'
               and s['values']['primary']==v['primary'] and not s['exit_errors'])
    r=case(lambda e,x,a,b:b[0].update(flag=False,vetoes=['RISK']))
    ok('no requalification',r['primary_status']=='priced')
    def blocked_entry(e,x,a,b):e['teams']['G0'].update(fault=True)
    r,s=trial(blocked_entry)
    ok('independent entry fault scope',r['primary_status']=='invalid_entry' and s['primary_status']=='priced')
    def only9(e,x,a,b):a.pop(0)
    ok('no 10 anchor',case(only9)['primary_status']=='no_ten')
    def only10(e,x,a,b):a[:]=[q for q in a if q['yes']!=9]
    ok('no 9 arm',case(only10)['primary_status']=='no_nine')
    def crossquote(e,x,a,b):
        for r in (a[0],b[0]):r.update(quote='R',symbol=r['base']+'R')
        # A lower-turnover ten has an available nine in Q. It must not replace the R anchor.
        attach(a[5],votes(10))
    r=case(crossquote)
    ok('quote reference locked',r['primary_status']=='quote_mismatch' and r['focal'][2]=='FX00AR')
    r=case(lambda e,x,a,b:a.reverse())
    ok('entry order independent',r['focal']==first['focal'] and r['control']==first['control'])
    def float_tie(e,x,a,b):
        attach(a[5],votes(10))
        a[0]['turnover']='9007199254740992'
        a[5]['turnover']='9007199254740993'
    ok('exact turnover beyond binary precision',case(float_tie)['focal'][2]=='FX00FQ')
    def exact_tie(e,x,a,b):
        attach(a[5],votes(10))
        a[5]['turnover']=a[0]['turnover']
        a.reverse()
    ok('exact turnover tie',case(exact_tie)['focal'][2]=='FX00AQ')
    def singleton(e,x,a,b):a[:]=a[:1]
    r=case(singleton)
    ok('singleton self draw',r['self_draw'] and r['values']['draw']==0 and
        r['values']['rank']==0 and r['values']['rank_multi'] is None)
    def missing_single(e,x,a,b):
        singleton(e,x,a,b)
        b.pop(0)
    r=case(missing_single)
    ok('unpriced self draw',r['self_draw'] and r['values']['draw'] is None and r['values']['rank'] is None)
    r=case(lambda e,x,a,b:b.pop(2))
    ok('missing passer',r['values']['primary'] is not None and r['values']['rank'] is None
        and r['values']['family'] is None)
    r=case(lambda e,x,a,b:b.pop(5))
    ok('missing low peer',r['values']['rank'] is not None and r['values']['family'] is None)
    def without12(e,x,a,b):a.pop(3)
    low=case(without12)
    ok('adding 12 cannot move boundary pair',low['values']['primary']==first['values']['primary']
        and low['leader']==first['eleven'] and low['twelve'] is None)
    ok('exact 11 unchanged',low['values']['exact11']==first['values']['exact11'])
    print('Verified',len(tests),'checks on synthetic data only.')
    print('Primary matched',h['primary_priced'],'across',h['comparisons']['primary']['priced_starts'],
          'starts. Gap fixture',c['primary_offers'],c['primary_qualified'],c['primary_priced'],'across 58 starts.')
    print('Common 10000-trial resampling, both block lengths checked. No real participant, quote or seed supplied.')

if __name__=='__main__':run()
