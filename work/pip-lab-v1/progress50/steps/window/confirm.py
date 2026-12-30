"""Accept a dated projection and exact independent reproduction only. No live reader invoked."""
from pathlib import Path
from decimal import Decimal
import runpy,sys,json,hashlib
F=Path(__file__).resolve().parent
S=F.parents[1]/'evidence/round36'
def raw(p):
    assert p.resolve()==p and p.is_file() and 0<p.stat().st_size<2_000_000
    return p.read_bytes()
def h(p):return hashlib.sha256(raw(p)).hexdigest()
def encode(d):return json.dumps(d,sort_keys=True,indent=2,allow_nan=False).encode()+b'\n'
def modules():
    assert h(F/'read.py')=='02dd7059a59f43c4b327493c3c4d99c96d2f3340e0b8a31e729b6bd1463eba97'
    assert h(S/'second.py')=='4f2488121a02e6f05d6bdf23f3cf77de54ebdc807a9a10c40155348070acdbe8'
    return runpy.run_path(str(F/'read.py')),runpy.run_path(str(S/'second.py'))
def identical(a,b):
    c=dict(a);d=dict(b)
    t=c.pop('coverage');w=d.pop('coverage')
    assert t.keys()==w.keys()=={'ok','start_gap_s','end_gap_s','max_gap_s'} and t['ok']is w['ok']is True
    for key in t.keys()-{'ok'}:
        assert abs(Decimal(str(t[key]))-Decimal(str(w[key])))<=Decimal('0.0000005')
    assert encode(c)==encode(d)
def rehearsals():
    # A made-up clock and a made-up buy. Never touch stored market records in this mode.
    r,s=modules()
    at=r['START']
    flags=dict(dex=True,source=True,confirmed=True,covered=True,same_mint=True,same_pool=True,
               migration=True,rug=True,macro=False,veto=True,route_also=False,exit_skipped=False)
    def row(i):
        stamp=at+10.123456+i*60.0+(0.1 if i%2 else 0)
        q=dict(i=i,cycle=i+1,asset=1,pool=2,at=stamp,migration_at=stamp-30,amount=None,back=None,threshold=515000,principal=500000,
                fee=20000,ceiling=None,quote=False,quote_reason='impact',macro_reason='route_impact',inferred='route_impact',base='SOL',
                impact_kind='above',band='1to2',side='buy')
        return dict(**q,**flags)
    rows=[row(i)for i in range(30)]
    def match():
        a=r['review'](rows)
        b=s['calculate'](s['decode'](encode(rows)))
        identical(a,b);return a
    absent=match()
    assert absent['all']['usable']==0 and absent['first']is None
    for x in [0,1,3,5,9]:
        n=[0,1,3,5,9].index(x)
        p=500000+int(x==1)
        floor=p-p//20
        back=[floor-1,floor,floor+39999,floor+40000,floor+40001][n]
        positive=n>=3
        rows[x].update(quote=True,quote_reason='verified',side='unknown',band='unknown',impact_kind='none',
                       amount=p,principal=p,threshold=floor+40000,back=back,ceiling=(back-floor)//2,
                       macro=positive,veto=not positive,macro_reason='approved'if positive else 'cost',
                       inferred='approved'if positive else 'cost')
    x=match()
    assert x['all']['usable']==5 and x['all']['changed']==2 and x['guard50']['changed']==1
    assert x['first']==5 and x['first_50']and x['qualified']==[5,9]
    rows[5]['migration_at']=rows[5]['at']-91
    assert match()['first']==9
    rows[5]['migration_at']=rows[5]['at']-90
    assert match()['first']==5
    # Keep known bad copies away from the real projection. The independent review must refuse.
    for key,v in [('ceiling',0),('threshold',0),('amount',0),('pool',1),('cycle',0),('macro',True),('i',7),('veto',False),('at',at+91)]:
        original=rows[0][key]
        rows[0][key]=v
        try:s['calculate'](rows)
        except (ValueError,AssertionError):pass
        else:raise AssertionError(key)
        rows[0][key]=original
    assert match()['first']==5
    print('SYNTHETIC ONLY. Both calculators matched. Nine malformed examples refused.')
def result():
    r,s=modules()
    assert not (F/'Missing.json').exists()
    obj=lambda p:s['decode'](raw(p))
    a=obj(F/'Attempt.json');c=obj(F/'Counts.json')
    assert a['start']==s['START']==r['START'] and a['end']==s['END']==r['END']
    assert a['end']+30<=a['when']<a['end']+600
    assert a['pins']==r['seals']()and a['underlying']==r['d'].inputs()and a['program']==h(F/'read.py')
    assert c['attempt']==h(F/'Attempt.json') and c['rows']==h(F/'Rows.json')
    assert c['disarmed_before']is c['disarmed_after']is c['public_only']is True and c['automatic_credit']is False
    rows=obj(F/'Rows.json')
    counts=c['study']
    independent=obj(S/'Result.json')
    assert encode(r['review'](rows))==encode(counts)
    assert encode(s['calculate'](rows))==encode(independent)
    identical(counts,independent)
    assert len(raw(S/'Review.md'))>200
    assert counts['verified_trades']==0 and counts['live_authority']is False
    first=counts['first']
    assert first==(counts['qualified']or[None])[0]
    if first is None:assert c['first_age_on_read_seconds']is None
    else:
        row=rows[first]
        ages=[Decimal(str(a['when']))-Decimal(str(row[k]))for k in ('at','migration_at')]
        assert [str(t)for t in ages]==c['first_age_on_read_seconds']and ages[0]>=0 and 0<=ages[1]-ages[0]<=90
        assert row['i']==first and row['asset']!=row['pool']and not row['veto'] and all(row[k] for k in s['_MARKET']+['migration','rug','macro'])
    return dict(reviewed_market=first is not None,first=first,first_50=counts['first_50'],first_usable=counts['first_usable'],
        rows=c['rows'],read=h(F/'read.py'),second=h(S/'second.py'),attempt=c['attempt'],counts=h(F/'Counts.json'),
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
