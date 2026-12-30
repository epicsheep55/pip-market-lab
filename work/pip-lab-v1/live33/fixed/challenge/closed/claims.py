"""Read-only challenge of the closed study. No application import, simulation or data acquisition."""
import ast
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[1]
STUDY = FIXED / 'operator/study'
CLOSED = STUDY / 'one'
PINS = {
    'Seals.json':'c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8',
    'release.py':'4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897',
    'compare.py':'2c96a1730d6f31cc045b671af98d969df0f8154140783ade3d3722bed3aa6ec4',
    'Registered.md':'5bcb148fc0e7284ae4335fabe14f2c92fae6b748d6702473c566b28a19bf1c7d',
    'Preflight.json':'826872afd5d7d7b2af500f7d08e845b324de418d244751e3a686150c0528128e',
    'Neutral.json':'b10e511342043274b8a75dea1d08084f94f5b2880621bda1c5e5e4a77a084062'
}


def read(path, digest):
    assert path.resolve()==path and path.is_relative_to(FIXED)
    raw=path.read_bytes()
    assert sha256(raw).hexdigest()==digest
    return raw


def unique(items):
    out=dict(items)
    assert len(items)==len(out)
    return out


def parse(raw):
    return json.loads(raw, object_pairs_hook=unique)


def definitions(raw):
    result = {}
    for node in ast.parse(raw).body:
        group = node.body if isinstance(node,ast.ClassDef) else (node,)
        for fn in group:
            if isinstance(fn,(ast.FunctionDef,ast.AsyncFunctionDef)):
                result[(node.name+'.' if node is not fn else '')+fn.name] = ast.dump(fn)
    return result


def verified_sources():
    parts = {k:read(STUDY/k,v) for k,v in PINS.items()}
    seals = parse(parts['Seals.json'])
    assert set(seals)=={'Research.json','Round1.json','Round2.json','Round3.json','Observations.json','Detail.json'}
    sealed = {name:parse(read(CLOSED/name,digest)) for name,digest in seals.items()}
    pre,reg=parse(parts['Preflight.json']),sealed['Research.json']
    assert pre['offline_pass'] is True and reg['code']==PINS['release.py'] and reg['plan']==PINS['Registered.md']
    assert reg==pre['release']|{k:reg[k] for k in ('sealed_us','start_us','until_us')}
    assert reg['start_us']-reg['sealed_us']==5_000_000 and reg['until_us']-reg['start_us']==1_800_000_000
    assert ''.join(reg['scheduled'])=='ABBA'+'BAAB'+'ABBA'
    assert reg['profile']['reference_only'] is True and reg['profile']['funded'] is False
    assert reg['profile']['cash']==reg['profile']['equity']==10.
    assert reg['synthetic_sizing']['equity']==8. and reg['synthetic_sizing']['cash']==7.4
    for rel,digest in reg['readers'].items():
        read(FIXED/'evidence50'/rel,digest)
    source_node, = [node.value for node in ast.parse(parts['release.py']).body
                    if isinstance(node,ast.Assign) and ast.unparse(node.targets[0])=='SOURCES']
    sources=ast.literal_eval(source_node)
    assert sources.keys()==reg['pins'].keys()
    for name,rel in sources.items():
        read(FIXED/rel,reg['pins'][name])
    prior,new=map(definitions,(parts['compare.py'],parts['release.py']))
    assert prior.keys()==new.keys() and len(new)==52
    changes=sorted(k for k in new if prior[k]!=new[k])
    assert set(changes)=={'Fence.begin','Study.collect','Study.rescue','acquire','make_register'}
    assert b'if tests:await asyncio.sleep(.035)' in parts['release.py']
    assert b'decision.approved is False' in parts['release.py']
    manifest=parse(read(FIXED/'operator/trial02.json',reg['trial']))
    model=read(FIXED/'operator/trial02/core/models.py',manifest['core/models.py'])
    assert b'MAX_SLIPPAGE_PCT = 1.0' in model and b'APPROVALS = 10' in model
    primary=sealed['Observations.json']
    detail=sealed['Detail.json']
    previous=seals['Research.json']
    for n in (1,2,3):
        key=f'Round{n}.json'
        record=sealed[key]
        assert record['previous']==previous and record['cycles']==primary['cycles'][4*(n-1):4*n]
        assert record['requests']==[r for r in detail['requests'] if (r['position']-1)//4==n-1]
        previous=seals[key]
    assert detail['terminal']==previous and detail['authorization'] is False
    independent=parse(parts['Neutral.json'])
    assert independent['sha256']==seals['Observations.json'] and independent['breaches']==[]
    return primary,detail,independent,reg,changes


def verify():
    data,d,neutral,reg,changes=verified_sources()
    counts=d['counts']
    assert d['statuses']=={kind+'_200':n for kind,n in counts.items()}
    assert sum(counts.values())==102 and counts['entry']==5 and counts.get('sale',0)==0
    assert counts['sales']==5 and counts['price']==4
    assert {r['kind'] for r in d['requests']}=={'price','entry'}
    phase=[r['position'] for r in d['requests'] if r['kind']=='price']
    refresh=[s['position'] for s in d['screens'] if 'ok' in
             (s['health']['new_pools'],s['health']['trending_pools'])]
    assert len(d['screens'])==12 and all(s['health']['state']=='partial' for s in d['screens'])
    assert refresh==phase==[1,4,7,10]
    calls=Counter((r['position'],r['slot']) for r in d['requests'] if r['kind']=='entry')
    diagnostics={(r['position'],r['slot']):r for r in d['diagnostics']}
    details={(r['position'],r['slot']):r for r in d['details']}
    assert len(diagnostics)==len(details)==36 and diagnostics.keys()==details.keys()
    cells=defaultdict(list)
    denials=Counter()
    votes=Counter()
    seen=set()
    assignments=[]
    for screen in data['cycles']:
        p=screen['position']
        method={'A':'order','B':'build'}[reg['scheduled'][p-1]]
        for row in screen['rows']:
            k=(p,row['slot'])
            timing,diagnostic=details[k],diagnostics[k]
            assert row['started'] is False and timing['dispatches']==calls[k] and timing['measures'] is None
            if row['coin'] in seen:
                assert diagnostic['reason']=='repeat' and row['attempt'] is None
                continue
            seen.add(row['coin'])
            a=row['attempt']
            if not a:
                assert diagnostic['reason']=='safety_refused' and row['preflight'] is False
                continue
            assert row['preflight'] is True and calls[k]==1 and diagnostic['reason']=='assigned'
            assert a['event']=='entry_refused' and a['method']==method and a['amount']==row['amount']
            assert a['bps']==(74 if method=='order' else 75)
            assert a['amount']!=diagnostic['target_8'] and diagnostic['target_8']*5==a['amount']*4
            assert diagnostic['yes']==2 and diagnostic['faults']==0
            votes.update(agent for agent,v in diagnostic['votes'].items() if v)
            cells[((p-1)//4+1,a['amount'])].append((p,method))
            denials[a['reason']]+=1
            assignments.append(k)
    assert len(seen)==8 and len(assignments)==neutral['assigned']==5
    assert votes==Counter(MIGRATION=5,RUG_GUARD=5)
    assert sorted({p for p,k in assignments})==refresh
    # Bound what any position-level allocation could identify for the observed eligibility pattern.
    # No outcome or assignment is swapped, imputed, resampled or pooled.
    supports=[]
    for (round_,amount),observed in sorted(cells.items()):
        positions=sorted(set(p for p,_ in observed))
        methods=sorted(set(m for _,m in observed))
        assert len(positions)==len(methods)==1
        supports.append(dict(round=round_,amount=amount,positions=positions,method=methods[0],assigned=len(observed)))
    assert len(supports)==4 and sorted(len(x) for x in cells.values())==[1,1,1,2]
    published={(r['round'],g['amount']):g for r in neutral['rounds'] for g in r['groups'] if g['assigned']}
    assert len(published)==4
    for s in supports:
        result=published[s['round'],s['amount']]
        assert result['availability']==[0,s['assigned']] and result['counts']['failure']==s['assigned']
        assert result['arm']==('A' if s['method']=='order' else 'B')
    return dict(registered_code=reg['code'],changed_after_previous_mock=changes,
                http_200=sum(counts.values()),jupiter_rates=counts['price'],jupiter_entry=counts['entry'],
                jupiter_exit=counts.get('sale',0),gecko_sale_pages=counts['sales'],partial_screens=12,
                positions_with_new_gecko_page=refresh,positions_with_quote_attempts=sorted(set(p for p,_ in assignments)),
                support=supports,comparisons_with_both_methods=0,would_allow_both_under_position_level_assignment=0,
                refusal_codes=dict(denials),affirmative_votes=dict(votes),matched_8_dollar_amounts=0,
                new_external_requests=0)


if __name__=='__main__':
    print(json.dumps(verify(),indent=2,sort_keys=True))
