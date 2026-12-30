"""Read-only PIP-87 evidence verification by default. CPython 3.12 -I -B -S."""
import hashlib
import json
from pathlib import Path
import re
import runpy
import sys

ROOT=Path(__file__).resolve().parent
def sha(p):
    return hashlib.sha256((ROOT/p).read_bytes()).hexdigest()

def get(name):
    return json.loads((ROOT/name).read_bytes())

NEW='test_anchor_precision test_discovery_collision'
ALL='test_actionable_rank test_discovery test_discovery_next test_direct_pools test_jupiter_leads test_flow_ids test_flow_overlap test_flow_search test_flow_ranking test_feeds test_funded_discovery test_public_context test_shortlist test_quiet_watches test_market_rotation test_affordable_markets test_flow_rotation test_weak_rotation test_adverse_rotation'+' '+NEW
TIME='test_anchor_precision test_public_context test_flow_ids test_flow_ranking'
SOURCES='test_discovery_collision test_discovery_next test_direct_pools test_jupiter_leads test_flow_ids test_flow_overlap test_flow_search test_flow_ranking test_funded_discovery test_quiet_watches test_shortlist'
RUNS=[
    ('Control.txt','control/scratch',NEW,16,9,1),
    ('First-both.txt','scratch',NEW,16,0,0),
    ('Clock-fixtures.txt','clock/scratch',TIME,36,0,0),
    ('Sources-fixtures.txt','sources/scratch',SOURCES,93,0,0),
    ('Original-and-new.txt','scratch',ALL,204,0,0),
    ('revision2/Challenge.txt','revision2/first/scratch','test_discovery_collision',13,2,0),
    ('revision2/New.txt','revision2/scratch',NEW,18,0,0),
    ('revision2/Clock-fixtures.txt','revision2/clock/scratch',TIME,36,0,0),
    ('revision2/Sources-fixtures.txt','revision2/sources/scratch',SOURCES,95,0,0),
    ('revision2/Original-and-new.txt','revision2/scratch',ALL,206,0,0)
]


def check():
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)
    assert sha('revision2/Versions.json')=='4602d03c0c9a29f39fac830b9c1525d18100763dcf8c37fe68ed7f358ffbc1ef'
    versions=get('revision2/Versions.json')
    assert sha('revision2/finish.py')==versions['checker']
    assert sha('revision2/both.json')=='a5cb8a5bfdfb98186fb8eb8862f5902444e425cb0f1abf3775ada2b73e0804ae'
    # Load only the two sealed local verifiers and their isolated comparison.
    verify=runpy.run_path(str(ROOT/'revision2/finish.py'))['main']
    verify.__globals__['__name__']=__name__
    verify('verify')
    receipt={}
    for name,folder,mods,tests,failed,errors in RUNS:
        d=ROOT/folder
        assert sha(d.parent/'offline.py')==versions['offline']
        for module in mods.split():
            assert (d/'tests'/(module+'.py')).is_file()
        rows=(ROOT/name).read_text(encoding='utf-8-sig').splitlines()
        assert len(rows)==failed+errors+1
        status=json.loads(rows[0])
        assert status.pop('elapsed')>=0
        assert status==dict(tests=tests,failed=failed,errors=errors,skipped=0,denied=0,expected_failures=0)
        receipt[name]=dict(folder=folder,modules=mods.split(),result=status,sha256=sha(name))
    for page in ('README.md','Discovery.md','Plan.md','revision2/Plan.md'):
        p=ROOT/page
        for link in re.findall(r'\]\(([^)]+)\)',p.read_text(encoding='utf8')):
            path,_,anchor=link.partition('#L')
            dest=(p.parent/path).resolve()
            assert dest.is_relative_to(ROOT.parents[1])
            assert dest.exists() or dest==ROOT/'Receipt.json',link
            if anchor: assert 0<int(anchor)<=len(dest.read_bytes().splitlines())
    critic='../discovery_critic/revision2.json'
    assert sha(critic)=='749485644fe12debfae4d5ea4b512252b128b2972dbe505563104bb9f888b2c2'
    independent=get(critic)
    assert independent['script']==sha('../discovery_critic/revision2.py')
    assert independent['status'].startswith('PASS') and independent['staggered_expiry_batches']==5
    for name,digest in independent['changes_sha256'].items():
        assert get('revision2/both.json')[name]==digest
    assert sha('../direct_admission/Evidence.json')==get('Design.json')['admission']
    assert sha('../direct_admission/Cache.json')==get('Design.json')['cached']
    snapshots=['README.md','Discovery.md','receipt.py','Plan.md','Design.json',
        'stage.py','Versions.json','Replay.json','replay.py','revision2/Plan.md',
        'revision2/Design.json','revision2/Versions.json','revision2/finish.py',
        'revision2/seal.py','revision2/verify.py','revision2/Replay.json',
        'revision2/both.json','revision2/both.diff','revision2/sources.diff',
        'revision2/clock.diff','revision2/increment.diff','../discovery_critic/receipt.json',critic,
        '../direct_admission/Evidence.json','../direct_admission/Before.json','../direct_admission/Cache.json']
    return dict(scope='Synthetic discovery only. Revision 2 supersedes the first combined copy.',
                before=versions['before'],fixture_command='project python 3.12 -I -B ../offline.py MODULES',
                runs=receipt,sha256={n:sha(n) for n in snapshots})


if __name__=='__main__':
    assert sys.argv[1:] in ([],['--record'])
    data=(json.dumps(check(),sort_keys=True,indent=2)+'\n').encode()
    out=ROOT/'Receipt.json'
    if sys.argv[1:]:
        with out.open('xb') as f:f.write(data)
    assert out.read_bytes()==data
    print('PASS',sha(out))
