"""Read-only reproduction of closed, entirely fictional rent comparisons."""
from fractions import Fraction as F
from hashlib import sha256
from itertools import product
from math import floor, ceil
from pathlib import Path
from runpy import run_path
import json,sys

HERE = Path(__file__).resolve().parent
MANIFEST = HERE.parent/'operator/trial01.json'
FILES = ('Plan.md','Trial.json','Owners.json','bounds.py','verify.py','Review.md','Handoffs.md',
         'reversal/accounts.py','reversal/credit.py','reversal/Source.md',
         'critic/challenge.py','critic/edge.py','critic/Source.md','Result.json')


def pack(d):
    return (json.dumps(d,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def sources(staged=False):
    assert digest(HERE/'Trial.json')=='757d08818f48c91f5c3ef5f3c07143b838f3ec94123f7b7240a1da4b70c1670e'
    t = json.loads((HERE/'Trial.json').read_bytes())
    assert digest(HERE/'Plan.md')==t['plan'] and digest(MANIFEST)==t['manifest']
    manifest = json.loads(MANIFEST.read_bytes())
    files = dict(t['files'])
    files['tests/test_admission.py']='516a16f9770489e7142e726d4d8be968c346808a47ba29277ab8ea17e8d3dffb'
    for name,value in files.items():
        assert manifest[name]==value,name
        if staged:
            assert digest(MANIFEST.parent/'staged'/name)==value,name
    return dict(source_files=len(files),trial=t['manifest'])


def module(path):
    return run_path(str(HERE/(path+'.py')))


def grid(n):
    return f'{n//10**14}.{n%10**14:014d}'


def cases(m,accounts,oracle):
    out = []
    for p,t,b in product(('spl','token2022'),('new','reuse'),('direct','reuse','new')):
        owner = b!='direct'
        structure = accounts(p,target='empty' if t=='reuse' else 'missing',
                             bridge='funded' if b=='reuse' else 'missing',
                             intermediate=owner,bridge_writable=owner,reverse_writable=owner,
                             setup=('target','bridge') if owner else ('target',))
        assert structure is not None
        created = sum(m['RENT'][n] for n in structure if n)
        for n in (420000,820000):
            row=m['bounds'](p,t,b,'59.66',order=n)
            assert row['rent']==created and row['measured_used']==(n==820000)
            assert row['entry_debit_ceil']<=820000
            r,need = row['raw'],row['native_need']
            assert m['cash_room'](row,r,need)
            assert not m['cash_room'](row,r-1,need)
            assert not m['cash_room'](row,r,need-1)
            assert m['cash_room'](row,r,10000000,initial=True)
            assert not m['cash_room'](row,r,9999999,initial=True)
            assert row['restore']==ceil(r+F((created+100000)*5966,100000))
            # Supplementary check at the single fixture, after endpoint work.
            # With a common independent spot, the two upper 3% quote bands
            # cancel spot and token precision. This is only an upper bound.
            same_spot_max = r*103*103//10000
            assert (row['restore']>same_spot_max)==(created>0)
            if row['opening']:
                assert row['need_both']<=same_spot_max
            edge,inc,why=m['limit'](p,t,b,n)
            last = floor(edge*10**14) if inc else ceil(edge*10**14)-1
            for delta in (0,1):
                s=grid(last+delta)
                check=oracle(p,t,b,s,order=n)
                assert check['opening']==(delta==0)
                got=m['bounds'](p,t,b,s,order=n)
                assert all(got[k]==v for k,v in check.items())
            out.append(dict(program=p,target=t,bridge=b,nominal=n,
                            limit_SOL_USD=str(edge),inclusive=inc,binding=why,
                            last_on_14_places=grid(last),at_fixture=row))
    return out


def build(staged=False):
    provenance=sources(staged)
    m=module('bounds')
    structural=module('reversal/accounts')
    independent=module('critic/challenge')
    tests=dict(accounts=structural['tests'](),credit=module('reversal/credit')['tests'](),
               challenge=independent['tests'](m['bounds']),
               edges=module('critic/edge')['tests'](m['bounds'],m['limit']))
    assert tests==dict(accounts=72,credit=7,challenge=64,edges=8)
    out=cases(m,structural['accounts'],independent['_oracle'])
    assert len(out)==24
    # At the highest allowed SOL price the funded plan's fee estimate
    # rounds up to .004. The plan arithmetic still clears 95% at maximal
    # accepted 1% slip and the default .30% swap fee, even at minimum size.
    assert ceil(F(8000,101)*F(1,2))==40
    assert (420000-4000)*(F(997,1000)*F(99,100))**2-4000 >= 399000
    return dict(synthetic=True,live_authority=False,verified_trades=0,checks=tests,
                trial=provenance,sol_fixture='59.66',usdc='1',fee_each_lamports=50000,
                cap_micro=820000,minimum_micro=420000,endpoint_checks=2*len(out),
                examples=out)


def release():
    return dict(files={n:digest(HERE/n) for n in FILES})


if __name__=='__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site
            and sys.flags.isolated and sys.dont_write_bytecode and sys.argv[1:] in ([],['--staged'])):
        raise SystemExit('Use isolated Python 3.12 -B -I -S with optional --staged')
    assert pack(release())==(HERE/'Release.json').read_bytes()
    result=build(staged=bool(sys.argv[1:]))
    assert pack(result)==(HERE/'Result.json').read_bytes()
    print('PASS, synthetic only',result['checks'],'edge probes',result['endpoint_checks'],
          'staged source rechecked',bool(sys.argv[1:]))
