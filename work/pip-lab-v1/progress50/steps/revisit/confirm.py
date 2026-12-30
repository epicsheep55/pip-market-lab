"""Accept a dated projection and exact independent reproduction only. No live reader invoked."""
from pathlib import Path
from decimal import Decimal
import runpy,sys,json,hashlib
F=Path(__file__).resolve().parent
S=F.parents[1]/'evidence/round46'
def raw(p):
    assert p.resolve()==p and p.is_file() and 0<p.stat().st_size<2_000_000
    return p.read_bytes()
def h(p):return hashlib.sha256(raw(p)).hexdigest()
def encode(d):return json.dumps(d,sort_keys=True,indent=2,allow_nan=False).encode()+b'\n'
def modules():
    assert h(F/'collect.py')=='ffc75c783aec63226906553af2db9ba8dbaadd6a38357e66cd217a7b74ecf829'
    assert h(S/'second.py')=='5d40934151bdf0572ec65ef70cc74cf6ee8f2e706923796bf79cc5eba7e75409'
    return runpy.run_path(str(F/'collect.py')),runpy.run_path(str(S/'second.py'))
def identical(a,b):
    c=dict(a);d=dict(b)
    t=c.pop('coverage');w=d.pop('coverage')
    assert t.keys()==w.keys()=={'ok','start_gap_s','end_gap_s','max_gap_s'} and t['ok']is w['ok']is True
    for key in t.keys()-{'ok'}:
        assert abs(Decimal(str(t[key]))-Decimal(str(w[key])))<=Decimal('0.0000005')
    assert encode(c)==encode(d)
def check(rows,counts,opt,independent,r,s):
    assert encode(r['simulation'](rows))==encode(opt)
    second=independent['original']
    identical(counts,{k:second[k]for k in counts})
    other=independent['delay']
    assert not other['live_authority'] and other['verified_trades']==0 and not other['established_safe']
    assert other['seconds']==120 and other['reject']is opt['reject_delay']
    assert not opt['changed_live_rule'] and not opt['approval_granted'] and opt['new_sales']==0
    for kind in ('hidden','retained'):
        assert other[kind+'_indices']==opt[kind+'_indices']
    for kind in ('all','retained','hidden'):
        a=opt[kind];b=other['totals'][kind]
        for k in ('rows','preliminary','usable','preliminary_usable','usable50'):
            assert a[k]==b[k]
        assert a['risk']==b['approved'] and a['verified']==b['market'] and a['pools']==b['markets'] and a['unique_sizes']==b['market_sizes']
        for size,n in a['sizes'].items():assert sum(x['principal']==int(size)for x in rows if kind=='all' or x['i']in other[kind+'_indices'])==n
    for x,y in [('first_preliminary','first_preliminary'),('usable','usable'),('first_price','new_price'),('risk','approved')]:
        assert opt['hidden'][x]==len(other['losses'][y])
    assert opt['all']['first_price']==len(second['new_price'])
    assert opt['all']['first_preliminary']==len(second['first_indices']['preliminary'])
    assert [v['i']for v in opt['comparisons']]==other['hidden_indices']
    for p,q in zip(opt['comparisons'],other['changes'],strict=True):
        assert p['i']==q['i'] and p['previous']==q['retained_veto']
        assert Decimal(p['elapsed'])==Decimal(q['elapsed_s'])
        assert set(p['different'])-{'verified_market'}<=set(q['information'])
        assert ('verified_market'in p['different'])==('market'in q['quality'])
    assert other['overlap']['occupied_seconds']==len(set(int(q['at'])for q in rows))
    assert opt['changed_hidden']<=len(other['information_changed'])
def rehearsals():
    r,s=modules()
    assert h(S/'check.py')=='a4b58018eee1c9699058ad03565c53df732a3f4283634d9f4d6282ba297452bf'
    tests=runpy.run_path(str(S/'check.py'));event=tests['event'];bundle=tests['bundle']
    from itertools import product
    number=0
    for price,approved,prelim,gap,size in product([None,420000,535000],[True,False],[True,False],[0,60,119,120,121],[500000,750000]):
        if approved and (price is None or size!=500000 or price!=535000):continue
        rawdata=encode(json.loads(tests['encode'](bundle(event(0),event(gap,size=size,prelim=prelim,approved=approved,back=price),event(121,prelim=True)))))
        rows=json.loads(rawdata)
        check(rows,r['review'](rows),r['simulation'](rows),s['calculate'](s['decode'](rawdata)),r,s)
        number+=1
    assert number==70
    print('PIP-387 matching synthetic controls',number)
def result():
    r,s=modules()
    assert not (F/'Missing.json').exists()
    obj=lambda p:json.loads(raw(p))
    a=obj(F/'Attempt.json');c=obj(F/'Counts.json')
    assert a['start']==s['START']==r['START'] and a['end']==s['END']==r['END']
    assert a['end']+30<=a['when']<a['end']+600
    assert a['pins']==r['seals']()and a['underlying']==r['d'].inputs()and a['program']==h(F/'collect.py')
    assert c['attempt']==h(F/'Attempt.json') and c['rows']==h(F/'Rows.json')
    assert c['disarmed_before']is c['disarmed_after']is c['public_only']is True and c['automatic_credit']is False
    rows=obj(F/'Rows.json')
    counts=c['study']
    independent=obj(S/'Result.json')
    assert encode(r['review'](rows))==encode(counts)
    assert encode(s['calculate'](s['decode'](raw(F/'Rows.json'))))==encode(independent)
    check(rows,counts,c['diagnostic'],independent,r,s)
    assert len(raw(S/'Review.md'))>200
    assert counts['verified_trades']==0 and counts['live_authority']is False
    first=counts['first']
    assert first==(counts['qualified']or[None])[0]
    if first is None:assert c['first_age_on_read_seconds']is None
    else:
        row=rows[first]
        ages=[Decimal(str(a['when']))-Decimal(str(row[k]))for k in ('at','migration_at')]
        assert [str(t)for t in ages]==c['first_age_on_read_seconds']and ages[0]>=0 and 0<=ages[1]-ages[0]<=90
        assert row['i']==first and row['asset']!=row['pool']and not row['veto'] and all(row[k] for k in ['confirmed','same_mint','same_pool','covered','source','dex','migration','rug','macro'])
    delay=independent['delay']
    return dict(scenario=dict(totals=delay['totals'],losses=delay['losses'],reject=delay['reject'],overlap=delay['overlap'],
                hidden_changes=c['diagnostic']['changed_hidden'],all_evidence_changes=len(delay['information_changed'])),
        applied=False,reviewed_market=first is not None,first=first,first_50=counts['first_50'],first_usable=counts['first_usable'],
        rows=c['rows'],read=h(F/'collect.py'),second=h(S/'second.py'),attempt=c['attempt'],counts=h(F/'Counts.json'),
        independent=h(S/'Result.json'),review=h(S/'Review.md'),price_credit=False,cost_credit=False,
        live_authority=False,verified_trades=0)
if __name__=='__main__':
    assert sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and __debug__ and sys.version_info[:2]==(3,12)
    assert sys.argv[1:]in (['synthetic'],['confirm'],['verify'])
    if sys.argv[1]=='synthetic':rehearsals()
    else:
        b=encode(result())
        dest=F/'Agreement.json'
        if sys.argv[1]=='confirm':
            with dest.open('xb')as f:f.write(b)
        assert raw(dest)==b
        print(h(dest),'historical review',json.loads(b)['reviewed_market'],'new paper sales',0)
