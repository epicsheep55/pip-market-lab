"""Verify baseline, isolated diffs, retained failures and aggregate evidence without executing the app."""
import difflib, hashlib, json, sys
from pathlib import Path
from collections import Counter

HERE=Path(__file__).resolve().parent
BASE=HERE.parent/'discovery_repair'/'revision2'
assert __debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
assert sys.version_info[:2]==(3,12)
assert sys.argv[1:] in ([],['--record'])
def sha(data):return hashlib.sha256(data).hexdigest()
def read(f):
    assert f.resolve()==f
    return f.read_bytes()
def pack(doc):return (json.dumps(doc,indent=2,sort_keys=True)+'\n').encode()

SNAPS={'baseline':'a5cb8a5bfdfb98186fb8eb8862f5902444e425cb0f1abf3775ada2b73e0804ae',
       'candidate':'43d1380ea2e81124997578c93d9b74a528fdfe601dfa0a7f1cab36ba2f19d342',
       'revision2':'a43fd624b15a23c730ba01ecc728139d56e8723eb1940616384c45e2aec73f5a',
       'revision3':'629b0680b81b6ce62ad907156742ed93edf99825f4d85d64f5292fd3b2038574',
       'revision4':'8c082d379df5df84b4b1b87acc8637693164fd759bdfce02d8f2b0d850b7a43e'}
runner='9f9e653d193e507b4a2f61d7fd34aa426d60e81f7e1bf0c64c698d8d0e4ca351'
srcs=['data/direct_pools.py','data/feeds.py','data/public_context.py']
a='tests/test_anchor_age.py'
p='tests/test_anchor_pressure.py'
modules='test_actionable_rank test_discovery test_discovery_next test_direct_pools test_jupiter_leads test_flow_ids test_flow_overlap test_flow_search test_flow_ranking test_feeds test_funded_discovery test_public_context test_shortlist test_quiet_watches test_market_rotation test_affordable_markets test_flow_rotation test_weak_rotation test_adverse_rotation test_anchor_precision test_discovery_collision test_anchor_age test_anchor_pressure'.split()

def verified(folder,files):
    assert sha(read(folder/'offline.py'))==runner
    root=folder/'scratch'
    assert {f.relative_to(root).as_posix() for f in root.rglob('*') if f.is_file()}==set(files)
    for f,h in files.items():
        assert (root/f).resolve().is_relative_to(root) and sha(read(root/f))==h,(folder.name,f)

def diff(name,keys):
    lines=[]
    for k in keys:
        def data(root):return read(root/'scratch'/k).decode().splitlines(keepends=True)
        old=data(BASE) if k in srcs else []
        lines.extend(difflib.unified_diff(old,data(HERE/name),fromfile='a/'+k if old else '/dev/null',
                                         tofile='b/'+k,n=3))
    return ''.join(lines).encode()

def collect():
    docs={}
    for n,h in SNAPS.items():
        root=BASE if n=='baseline' else HERE/n
        b=read(root/('both.json' if n=='baseline' else 'Manifest.json'))
        assert sha(b)==h
        table=docs[n]=json.loads(b)
        verified(root,table)
        if n=='baseline':
            assert len(table)==332
            continue
        s=json.loads(read(root/'Seal.json'))
        assert s['manifest']==h and s['archived']==SNAPS['baseline'] and s['offline']==runner
        keys=srcs+[a]+([] if n=='candidate' else [p])
        assert sorted(k for k,v in table.items() if docs['baseline'].get(k)!=v)==keys==s['changed']
        assert set(docs['baseline']).issubset(table)
        for path,parts,field in (('Sources.diff',srcs,'source_patch'),('All.diff',keys,'full_patch')):
            archive=read(root/path)
            assert sha(archive)==s[field] and archive==diff(n,parts)
    verified(HERE/'control',docs['baseline']|{a:docs['candidate'][a]})
    for f,x,y in (('comparison','candidate','revision2'),('comparison2','revision2','revision3'),
                  ('comparison3','revision3','revision4')):
        verified(HERE/f,docs[x]|{p:docs[y][p]})
    result={}
    for f,count,fail in (
        ('Control',13,5),('First',13,0),('First-all',219,0),('Pressure-fail',25,8),
        ('Revision2-new',38,0),('Revision2-all',244,0),('Lineage-fail',37,5),
        ('Revision3-new',50,0),('Revision3-all',256,0),('Indirect-fail',42,3),
        ('Revision4-new',55,0),('Revision4-all',261,0)):
        lines=read(HERE/(f+'.txt')).splitlines()
        status=json.loads(lines[0])
        status.pop('elapsed')
        assert status==dict(tests=count,failed=fail,errors=0,denied=0,skipped=0,expected_failures=0)
        assert len(lines)==fail+1
        result[f]=status
    frame_hash=sha(read(HERE/'test_age_matrix.py'))
    frames={}
    tally={}
    for n in SNAPS:
        root=HERE/'matrix'/n
        assert frame_hash==sha(read(root/'scratch/tests/test_age_matrix.py'))
        b=read(root/'Frames.json')
        trials=json.loads(b)
        assert len(trials)==1488
        frames[n]=sha(b)
        for row in trials.values():
            assert all(0<x==y<=30 for x,y,_ in row['lookups'])
            assert sum(x for x,_,_ in row['lookups'])==row['total']==row['distinct']
            assert row['raw']<=100
        if n=='baseline':
            original=trials
            continue
        audit=json.loads(read(root/'Comparison.json'))
        assert audit['source']==dict(snapshot=SNAPS['baseline'],matrix=frames['baseline'])
        assert audit['target']==dict(snapshot=SNAPS[n],matrix=frames[n])
        assert audit['fixture']==frame_hash and audit['checker']==sha(read(HERE/'compare_matrix.py'))
        assert audit['violations']==({'extra_group':54} if n=='candidate' else {})
        tally[n]=audit['scans']
        if n!='revision4':continue
        check=Counter()
        for label,new in trials.items():
            old=original[label]
            if label.endswith(('/fresh','/boundary')):assert old==new
            assert new['raw']==old['raw'] and new['panels']==old['panels']
            assert len(new['lookups'])<=len(old['lookups']) and new['total']<=old['total']
            capacities=iter(x for x,_,_ in old['lookups'])
            for size,_,_ in new['lookups']:
                assert any(prev>=size for prev in capacities)
            if new['lookups']==old['lookups']:check['same_ordered_requests']+=1
            elif new['total']==old['total']:check['same_count_changed_requests']+=1
            else:check['fewer_ids']+=1
            if len(new['lookups'])<len(old['lookups']):check['fewer_groups']+=1
        assert check==Counter(same_ordered_requests=1112,same_count_changed_requests=120,
                             fewer_ids=256,fewer_groups=61)
    proof={}
    for stem in ('FourthTally','FourthMixed','FourthIndirect','FourthQuiet','FourthTiming'):
        b=read(HERE/'critic'/(stem+'.json'))
        proof[stem]=sha(b)
        doc=json.loads(b)
        assert doc['manifest']==SNAPS['revision4']
        if stem=='FourthTally':
            assert proof[stem]=='49187b4806f17a9763a99e69f22b28f59371e87ab99e6ac45fe6fdc8bfa790ed'
            for k,h in doc['pins'].items():
                assert sha(read(HERE/'critic'/(k if k.endswith('.py') else k+'.json')))==h
            sections=doc['sections'].values()
            assert [sum(r[key] for r in sections) for key in ['frames','before','after']]==[1209,2129,2083]
            assert all(not any(r[x] for x in ('added_calls','capacity_breach','duplicate','more_ids','panel_delta'))
                       and r['max_batch']<=30 for r in sections)
            assert doc['fractional']['cached_at_exact_max']==1000 and doc['fractional']['cached_beyond_max']==0
        if stem=='FourthMixed':assert doc['summary']=={'different_from_live':294,'frames':1152}
        if stem=='FourthIndirect':assert len(doc['cases'])==96 and not doc['accepted_outside_selection']
        if stem=='FourthQuiet':
            assert len(doc['frames'])==12 and all(not (r['added'] or r['omitted']) for r in doc['frames'].values())
        if stem=='FourthTiming':
            assert doc['cases']==len(doc['cases_by_duration'])==480 and not doc['differences']
    proof['Final']=sha(read(HERE/'critic'/'Final.json'))
    assert proof['Final']=='8d04b9acf31f60682faba133a285adf3ef177ccb635a5b853c48c8c541006ac4'
    paths=[f for f in HERE.iterdir() if f.suffix in {'.md','.py','.txt'} and f.name!='README.md']
    for n in SNAPS:
        if n=='baseline':continue
        paths.extend([HERE/n/k for k in ('Seal.json','Manifest.json','Sources.diff','All.diff')])
        paths.append(HERE/'matrix'/n/'Comparison.json')
    return dict(baseline=SNAPS['baseline'],copies=SNAPS,runner=runner,trial_modules=modules,
                fixture_groups=result,comparison_frames=frames,matrix=tally,revision4_counts=check,
                review=proof,files={f.relative_to(HERE).as_posix():sha(read(f)) for f in paths})
if __name__=='__main__':
    output=pack(collect())
    dest=HERE/'Receipt.json'
    if sys.argv[1:]:
        with dest.open('xb') as f:f.write(output)
    assert read(dest)==output
    print('PIP-123 receipts verified',sha(output))
