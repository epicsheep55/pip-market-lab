"""Only the sealed anonymous comparison, with static checks on its monetary gates."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import ast
import json

HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[1]
STUDY = FIXED/'operator/study'
TREE = FIXED/'operator/trial02'
SEAL = 'c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8'


def checked(path, expected):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError('Changed source ' + path.name)
    return raw


def load():
    seals = json.loads(checked(STUDY/'Seals.json',SEAL))
    data = {name:json.loads(checked(STUDY/'one'/name,digest)) for name,digest in seals.items()}
    config = data['Research.json']
    checked(STUDY/'release.py',config['code'])
    checked(STUDY/'Registered.md',config['plan'])
    assert config['scope']=='no wallet, no fees, no signing'
    assert config['profile']['reference_only'] is True
    assert config['profile']['funded'] is False and data['Detail.json']['authorization'] is False
    assert config['profile']['equity']==10 and config['synthetic_sizing']['equity']==8
    return config,data['Observations.json']['cycles'],data['Detail.json']


def threshold(p, gas):
    """Both figures are before new deposits, in millionths at par."""
    if type(p) is not int or p not in (400000,500000,600000,750000):
        raise ValueError('Unrepresented size')
    if type(gas) is not int or gas not in (3000,20000,30000) or (gas==30000 and p>500000):
        raise ValueError('Outside the applicable assumption set')
    return dict(need95=(95*p+99)//100 + 2*gas,restore=p+2*gas)


def economics(p):
    # The reference configuration uses 5% when non-calm. Neither profile
    # can reach its observed 7.5% allocation in that condition.
    fees = (20000,30000) if p in (400000,500000) else (20000,)
    return dict(principal=p, reference_choices=[dict(each=g,**threshold(p,g)) for g in fees],
                recorded_plan_fee=None, actual_fee=None, held=None, minimum=None,
                lower_illustration=dict(each=3000,**threshold(p,3000)))


def observed(config,cycles,detail):
    """Close amounts only on the original first-seen assignments. No market identifiers emitted."""
    diag={(d['position'],d['slot']):d for d in detail['diagnostics']}
    dispatched=Counter((r['position'],r['slot']) for r in detail['requests'] if r['kind']=='entry')
    assert not any(r['kind']=='sale' for r in detail['requests'])
    seen=set()
    reasons,review,held,repeat,by_round = (Counter() for _ in range(5))
    assignments=[]
    for cycle in cycles:
        pos=cycle['position']
        group=(pos-1)//4+1
        expected={'A':'order','B':'build'}[config['scheduled'][pos-1]]
        for row in cycle['rows']:
            key=pos,row['slot']
            d=diag[key]
            assert row['selected'] and not row['started']
            ref,target=row['amount'],d['target_8']
            assert (ref,target) in ((500000,400000),(750000,600000))
            review[ref,target]+=1
            if row['coin'] in seen:
                assert row['preflight'] is None and d['reason']=='repeat'
                repeat[ref,target]+=1
            else:
                seen.add(row['coin'])
                if row['preflight'] is False:
                    assert d['reason']=='safety_refused'
                    held[ref,target]+=1
                else:
                    assert row['preflight'] is True and d['reason']=='assigned'
            if row['preflight'] is not True:
                assert row['attempt'] is None and not dispatched[key]
                continue
            a=row['attempt']
            assert a['amount']==ref and a['method']==expected and a['event']=='entry_refused'
            assert a['bps']=={'order':74,'build':75}[expected] and dispatched[key]==1
            assert d['votes']['MACRO_CHIEF'] is False and d['macro_observed'] is True
            assert d['flags']['macro'] is True and d['flags']['rate'] is True
            by_round[group,expected,ref]+=1
            reasons[a['reason']]+=1
            assignments.append(key)
    assert len(seen)==8 and len(assignments)==5 and Counter(assignments)==dispatched
    assert all(d['measures'] is None for d in detail['details'])
    assert len(detail['details'])==sum(review.values())==36
    tiers=[]
    for ref,target in sorted(review):
        total=review[ref,target]
        eligible=total-held[ref,target]-repeat[ref,target]
        assert eligible==sum(n for (_,_,r),n in by_round.items() if r==ref)
        tiers.append(dict(reference_raw=ref,target8_raw=target,reviews=total,
                          repeats=repeat[ref,target],safety_holds=held[ref,target],
                          first_seen=total-repeat[ref,target],assigned=eligible,
                          request_entries=eligible,request_exits=0,pair_events=0,
                          usable_for_cost=0,reference_price_pass_fraction=None,
                          native_requests=0,native_price_pass_fraction=None))
    return dict(positions=len(cycles),reviews=sum(review.values()),distinct=len(seen),
                entry_refusals=dict(sorted(reasons.items())),tiers=tiers,
                assigned_groups=[dict(round=r,method=method,amount=p,assigned=n,
                    pairs=0) for (r,method,p),n in sorted(by_round.items())],
                conditionals=[economics(p) for p in sorted({n for pair in review for n in pair})],
                technical_pairs=0, economic_receipts=0, paper_buys=0, paper_sales=0,
                paper_cash_moved=0, realized_result=None, unknown_market_costs=True,
                actual_fee_breakdown=None,fee_only_reclassifications=0,
                counterfactual_market_passes=None)


def guards(config):
    """Inspect only the exact staged sources. No imports of collectors or account code."""
    manifest=json.loads(checked(TREE.with_suffix('.json'),config['trial']))
    def source(path):
        return ast.parse(checked(TREE/path,manifest[path]))
    def select(path,names,scope):
        nodes=[n for n in source(path).body if isinstance(n,ast.FunctionDef) and n.name in names]
        assert {n.name for n in nodes} == set(names)
        exec(compile(ast.Module(nodes,[]),path,'exec',dont_inherit=True),scope)
    # A plan with no gas field forces a hard error if it is accessed.
    scope={'Candidate':object,'Plan':object}
    select('agents/proof.py',('quote_problem','route_risk'),scope)
    missing=SimpleNamespace(quote_full=False,quote_status='')
    for plan in (object(),SimpleNamespace(gas_usd=.02),SimpleNamespace(gas_usd=.03),
                 SimpleNamespace(gas_usd=.003),SimpleNamespace(gas_usd=0)):
        assert scope['route_risk'](missing,plan,1000)=='Missing full entry and exit quotes'
    select('data/select_preview.py',('_reference','disconnected','_number'),scope)
    size_guard=scope['_reference']
    allowed={str(p):size_guard(config['profile'],'live',True,p/1000000)
             for p in (400000,500000,600000,750000)}
    assert allowed=={'400000':False,'500000':True,'600000':True,'750000':True}
    dispatcher=ast.parse(checked(FIXED/'routing/control/dispatcher.py',config['pins']['route']))
    dispatch,=[n for n in dispatcher.body if getattr(n,'name',None)=='dispatch']
    attrs={n.attr for n in ast.walk(dispatch) if isinstance(n,ast.Attribute)
           and isinstance(n.value,ast.Name) and n.value.id=='plan'}
    assert attrs=={'amount'}
    assert not any(isinstance(n,ast.Attribute) and n.attr=='gas_usd' for n in ast.walk(dispatcher))
    cold=ast.unparse(source('agents/trade.py'))
    assert "gas = GAS_USD if calm else round(GAS_USD + 0.01, 2)" in cold
    assert "allocation = '0.05'" in cold and "if calm and number(c.liquidity_usd, 50000)" in cold
    assert "GAS_USD = 0.02" in ast.unparse(source('core/models.py'))
    return dict(missing_precedes_gas=True,public_size_test_only=allowed,
                dispatch_plan_fields=sorted(attrs),reference_gas_recorded=False)
