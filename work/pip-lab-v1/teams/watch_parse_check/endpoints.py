"""Independent hand-labelled endpoint cases and altered-summary tests."""
from copy import deepcopy
from itertools import product
from pathlib import Path
import json, math, sys
import importlib.util as util

HERE=Path(__file__).resolve().parent
spec=util.spec_from_file_location('raw_fixtures',HERE/'probe.py')
raw=util.module_from_spec(spec)
spec.loader.exec_module(raw)
S, edit, base = raw.sample, raw.edit, raw.BASE


def cases(m):
    tests, failures = 0, []
    def case(label, tape, outcome, detail=None, extra=None, **overrides):
        nonlocal tests
        tests+=1
        # Expected primary columns come from the case labels. No second
        # implementation receives the original IDs or the raw evidence.
        expect=dict.fromkeys(m.KEYS,0)
        if outcome:
            expect.update(starts=1,at_other=1)
            expect[outcome]=1
            if outcome in ('smaller','larger','exact'):
                expect.update(same_input=1,not_larger_input=1,bounded=1)
            if outcome=='exact':
                expect.update(exact_guard=1)
        expect.update(overrides)
        def answer(projected):
            assert len(projected)==len(tape)
            for item in projected:
                assert set(item)=={'pool','t','cycle','guard','goal','scale','amount','units','back','buy','sell'}
                assert type(item['pool']) is int
            return expect
        try:
            data=m.measure([m.parse(x,base) for x in reversed(tape)],answer)
            assert data['pairs']==expect
            assert all(data['detail'][k]==v for k,v in (detail or {}).items())
            assert all(data['scope'][k]==v for k,v in (extra or {}).items())
        except (AssertionError,ValueError,KeyError,TypeError):
            failures.append(label)
            return None
        return data

    a,b,c=S(),S(1000,5),S(1050,6)
    one=case('base',[a,b],'exact',dict(at_75=1,equal_back=1,lower_input=1,also_reverse_clock=1),dict(start_bridged=1))
    case('other program both',[S(program=raw.EXT),S(1000,5,program=raw.EXT)],'exact')
    case('direct',[S(quoted=raw.USDC),S(1000,5,quoted=raw.USDC)],'exact',extra=dict(start_direct=1))
    for label,later,reason in [
        ('program',S(1000,5,program=raw.EXT),'changed_route'),
        ('denomination',S(1000,5,quoted=raw.USDC),'changed_route'),
        ('venue',edit(b,inner={'dex_id':'raydium'}),'changed_route'),
        ('missing program',edit(b,top={'token_program':'unknown'},inner={'token_program':''}),'changed_route'),
        ('missing quote',edit(b,top={'quote_coverage':False},inner={'quote_full':False}),'no_full'),
        ('quote mismatch',edit(b,inner={'quote_mint_in_scope':raw.synthetic_key(15)}),'later_invalid'),
        ('changed size evidence',edit(b,top={'amount':.5}),'later_invalid'),
        ('later gross price missing',edit(b,inner={'return_quote_raw':None}),'later_invalid')]:
        case('first '+label,[a,later,c],'unpriced',{reason:1})
    case('changed pool',[a,S(1000,5,pool=3,guard=False),c],'exact',extra=dict(pools=2,no_guard=1))
    case('changed mint',[a,S(1000,5,token=3,guard=False),c],'exact',extra=dict(pools=2,no_guard=1))
    case('lost guard',[a,S(1000,5,guard=False),c],'exact',exact_guard=0)
    case('lost coverage',[a,edit(b,top={'migration_coverage':False}),c],'exact',exact_guard=0)
    case('late start',[S(5400,2)],None,extra=dict(no_opening=1))
    case('last admissible start',[S(5399.999,2),S(6899.999,3)],'exact')
    case('first possible start',[S(0,2),S(900,3)],'exact')
    case('before endpoint',[a,S(999.999,5)],'absent')
    case('last endpoint',[a,S(1600,5)],'exact')
    case('outside endpoint',[a,S(1600.001,5)],'absent')
    case('one ULP early',[a,dict(b,at=math.nextafter(base+1000,-math.inf))],'absent')
    case('one ULP late',[a,dict(S(1600,5),at=math.nextafter(base+1600,math.inf))],'absent')
    case('reverse outside',[a,edit(b,inner={'exit_quote_at':base+999.999}),c],'mistimed')
    case('secondary clock only',[edit(a,inner={'exit_quote_at':base+99}),S(1600,5)],'exact',dict(also_reverse_clock=0))
    case('later smaller',[a,S(1000,5,units=112232),c],'smaller')
    case('later larger',[a,S(1000,5,units=112234),c],'larger')
    case('earliest missing scale',[S(digits=None),S(105,7),b],'unknown_scale')
    case('later invalid precision',[a,S(1000,5,digits=True),c],'unknown_scale')
    case('later changed precision',[a,S(1000,5,digits=8),c],'scale_conflict')
    case('backwards before invalid quote',[a,edit(b,top={'cycle':3},inner={'quote_full':False}),c],'backwards')
    case('tie before absence',[a,S(100,2,amount=500000)],'tie',dict(at_50=1,at_75=0))
    case('tie before backwards',[a,S(1000,2),b,c],'tie')
    case('missing quote at start then valid',[edit(a,inner={'quote_full':False}),b,S(1900,7)],'exact')
    case('same raw different declared scale',[S(digits=18),S(1000,5,digits=0)],'scale_conflict')
    for amt, tier, key in [(420000,420000,'at_floor'),(620000,620000,'at_middle'),(820000,820000,'at_cap')]:
        tparams={420000:{'liquidity_usd':30000},620000:{},820000:{'liquidity_usd':100000,'whale_wallets':3}}[tier]
        start=edit(S(amount=amt),inner=tparams)
        args=dict(matched_tier=1,at_other=0,exact_tier=1,exact_fit=int(amt<820000))
        args[key]=1
        case('goal '+key,[start,S(1000,5,amount=amt,back=amt)],'exact',
             dict(equal_input=1,idle_82_at_cap=int(amt==820000)),**args)
    for delta,prev,qty in product((-1,0,1),(-1,0,1),(-1,0,1)):
        back=750000+delta
        first=edit(a,inner={'return_quote_raw':back-prev})
        later=S(1000,5,units=112233+qty,back=back)
        exact=int(qty==0)
        mark={'equal_input':int(delta==0)*exact,'lower_input':int(delta<0)*exact,
              'equal_back':int(prev==0)*exact,'lower_back':int(prev<0)*exact,'higher_back':int(prev>0)*exact}
        case('raw signs',[first,later],('smaller','exact','larger')[qty+1],mark,
             positive=int(delta>0)*exact,bounded=int(delta<=0))
    for pos in (a,S(200,4,pool=3)):
        tests+=1
        try:
            m.measure([m.parse(x,base) for x in (a,pos)],lambda _: {})
        except ValueError as exc:
            if str(exc)!='duplicate':
                failures.append('wrong duplicate reason')
        else:
            failures.append('duplicate cycle and mint')
    altered=[]
    if one:
        for section,change in [('scope',{'guarded_rows':0}),('scope',{'guarded_usable_rows':0}),
                                ('scope',{'usable_rows':0}),('pairs',{'matched_tier':1}),
                                ('detail',{'exact_at_42':1,'exact_other':0})]:
            fake=deepcopy(one)
            fake[section].update(change)
            try:
                m.validate(fake)
            except ValueError:
                pass
            else:
                altered.append(next(iter(change)))
    return dict(endpoint_cases=tests,endpoint_failures=failures,altered_accepted=altered)


def report(name):
    assert sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and __debug__
    study=raw.LAB/'watch_lots'
    adapter_file={'first':HERE/'First.py','revised':HERE/'Revised.py','current':study/'match.py'}[name]
    m,pin=raw.adapter(adapter_file)
    assert raw.SEALED['plan']==raw.digest((HERE/'Plan.md').read_bytes())
    assert all(raw.digest((raw.COPIED/k).read_bytes())==v for k,v in raw.SEALED['sources'].items())
    result=dict(adapter=pin,probe=raw.digest((HERE/'probe.py').read_bytes()),endpoints=raw.digest(Path(__file__).read_bytes()),
                staged_sources_checked=len(raw.SEALED['sources']),**raw.challenge(m),**cases(m))
    if name=='current':
        result['study_plan']=raw.digest((study/'Plan.md').read_bytes())
    return result


if __name__=='__main__':
    result=report(sys.argv[1])
    print(json.dumps(result,indent=2))
