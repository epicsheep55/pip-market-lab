"""Offline reproduction on invented numbers only, using the sealed cost model."""
from pathlib import Path
from hashlib import sha256
from runpy import run_path
import json,sys

HERE=Path(__file__).resolve().parent
FILES=('Plan.md','Owners.json','intervals.py','verify.py','reversal/interval.py','reversal/rate.py',
       'critic/challenge.py','critic/public.py','Handoffs.md','Review.md','Result.json')


def pack(data):
    return (json.dumps(data,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def load(name):
    return run_path(str(HERE/(name+'.py')))


def sources():
    assert digest(HERE/'Plan.md')=='d11d935add828d7378e8b9b9f4ef79151e7cc6c345bb395a0fb842ca626e72f7'
    for folder,expected,key in (
        (HERE.parent,'a2f710ff6eadc0d80e364acf4c4b836f85ad8d2292712fd3e42f0e0d4303df8f','model.py'),
        (HERE.parent/'next','9780af556d92d1992165b41f1d5d6f81c9fae4648ba0a6ff56a7c9d0c7770fd0','row.py')):
        stamp=folder/'Release.json'
        assert digest(stamp)==expected
        assert json.loads(stamp.read_bytes())['files'][key]==digest(folder/key)


def compare(m,row):
    out=m['assess'](row)
    assert out['status']!='withheld'
    assert all(out[k] is None for k in ('actual_fee','actual_profit','setup','eligibility'))
    assert out['verified_trades']==0 and out['live_authority'] is False
    limits=out['intervals']
    top=limits['ceiling']
    # Check the same gross and maximal allowed rent in the sealed independent
    # one-row ceiling model, then raise setup by the smallest possible unit.
    for key in ('guard_max','cash_max','combined_max'):
        maximum=top[key]
        for rent in {0,754475,5000000,maximum,maximum+1 if maximum is not None else 0}:
            if rent is None or rent>5000000:
                continue
            pair=row['pair']
            c=m['PRIOR']['thresholds'](row['sol'],row['rate'],rent,pair['sell_min'],
                                       row['spot']*pair['buy_min'])
            guard=c['cap_ok'] and c['recovery'] and c['opening']
            cash=pair['sell_min']>=c['restore']
            good=dict(guard_max=guard,cash_max=cash,combined_max=guard and cash)
            assert good[key]==(maximum is not None and rent<=maximum)
        series=[limits[t][key] for t in ('zero','best_policy','ceiling')]
        bounds=[-1 if n is None else n for n in series]
        assert bounds==sorted(bounds,reverse=True)
    return dict(terms=row,outcome=out)


def demonstrations(m):
    a=compare(m,m['example'](490000,1,474999,'1'))
    b=compare(m,m['example'](495000,1,481000,'1'))
    c=compare(m,m['fixture']())
    assert a['outcome']['intervals']['condition']=='impossible_even_free'
    assert b['outcome']['intervals']['ceiling']['guard_max']==989215
    assert b['outcome']['intervals']['zero']['cash_max'] is None
    assert a['outcome']['status']==b['outcome']['status']=='reference_block'
    assert c['outcome']['status']=='conditional'
    d=c['outcome']['intervals']
    assert d['ceiling']['guard_max']==1025980 and d['best_policy']['guard_max']==1075979
    assert d['ceiling']['combined_max']==147916 and d['zero']['cash_max']==247916
    assert d['zero']['cash_max'] < 754475 <= d['ceiling']['guard_max']
    # Separate hypothetical monetary proofs. Never mutate an issued rate.
    stress=[compare(m,m['example'](125,4096,517375,r)) for r in ('0.995','1')]
    assert stress[0]['outcome']['status']=='reference_block' and stress[1]['outcome']['status']=='conditional'
    assert stress[0]['outcome']['reference']['need95']==517588
    for orig,amount,expected in ((a,475000,'impossible_with_sale_reserve'),
                                  (b,480999,'depends_on_entry_fee'),
                                  (c,517374,'depends_on_setup')):
        t=orig['terms']
        row=m['example'](t['pair']['buy_out'],t['spot'],amount,t['rate'])
        check=compare(m,row)['outcome']
        assert check['intervals']['condition']==expected and check['status']=='reference_block'
    return dict(cases=[a,b,c],rate_controls=stress)


def build():
    sources()
    m=load('intervals')
    tests=dict(cash=load('reversal/interval')['tests'](m['intervals']),
               conversion=load('reversal/rate')['tests'](m['MODEL']['paired'],m['intervals']),
               integer_search=load('critic/challenge')['tests'](m['intervals']),
               public_status=load('critic/public')['tests'](m['assess'],m['fixture']))
    assert list(tests.values())==[12,9,66,46]
    return dict(synthetic=True,verified_trades=0,live_authority=False,tests=tests,
                **demonstrations(m))


def release():
    return dict(files={key:digest(HERE/key) for key in FILES})


if __name__=='__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site
            and sys.flags.isolated and sys.dont_write_bytecode and len(sys.argv)==1):
        raise SystemExit('Use Python 3.12 -B -I -S, no arguments')
    assert pack(release())==(HERE/'Release.json').read_bytes()
    result=build()
    assert pack(result)==(HERE/'Result.json').read_bytes()
    print('PASS synthetic only',sum(result['tests'].values()),'checks',
          len(result['cases']),'base cases',len(result['rate_controls']),'rate controls')
