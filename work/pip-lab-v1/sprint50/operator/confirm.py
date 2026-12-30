"""Record the 50 separate research deliveries without counting a sale or a vote."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parent.parent
SPRINT = HERE.parent
OUT = HERE / 'Delivery.json'
REPLAY = ['market/read_bound.py','routes/verify.py','cost/verify.py','signal/verify.py','creative/replay.py verify c6610b141a4111773d47c232a6f562a2d07ec5dc0567a532bb722bde61e3b08f','creative/availability/lot_check.py','creative/critic/check.py','stocks/replay.py check','stocks/compare.py check','news/verify.py','world/import/check.py','world/challenge/check.py','world/challenge/reference_check.py','robust/verify.py','evidence/verify.py','operator/cohort/starts.py verify','operator/cohort/match.py']
SPECIAL = {
    'creative': ('Prior','Freeze','Audit','Challenge'),
    'stocks': ('Freeze','Review','Review','Review'),
    'evidence': ('Sources','Overlap','Review','Challenge'),
    'signal': ('Findings',)*4,
}

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def check():
    m = HERE / 'Assignments.json'
    j = json.loads(m.read_bytes())
    rows, owners, titles, files, tasks, areas, hashes = [], set(), set(), set(), set(), set(), set()
    def add(a, owner, scope, kind, path):
        p = SPRINT / a['area'] / path
        assert p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(SPRINT)
        assert p.read_text(encoding='utf-8').strip().startswith('#') and p.stat().st_size > 180
        rel = p.relative_to(SPRINT).as_posix()
        h = digest(p)
        assert h not in hashes and owner not in owners and scope not in titles and rel not in files
        hashes.add(h)
        owners.add(owner)
        titles.add(scope)
        files.add(rel)
        rows.append(dict(task=a['task'],owner=owner,role=kind,path=rel,sha256=h))
    for a in j['items']:
        area = a['area']
        assert area not in areas and a['task'] not in tasks and len(a['workers']) == 4
        areas.add(area)
        tasks.add(a['task'])
        add(a, a['lead'], a['deliverable'], 'lead', 'Review.md')
        names = SPECIAL.get(area, ('Review',)*4)
        for i,w in enumerate(a['workers']):
            assert w['id'].startswith(a['lead']+'/')
            sub = w['id'].split('/')[-1].removeprefix('news_')
            add(a, w['id'], w['work'], 'challenge' if i==3 else 'specialist', sub+'/'+names[i]+'.md')
    assert tasks == {'PIP-'+str(n) for n in range(610,620)}
    assert len(areas) == len(tasks) == j['teams'] == 10
    assert len(rows) == j['distinct_agents'] == j['distinct_scopes'] == 50
    assert not j['includes_operator'] and j['orders'] == j['additions_to_trading_votes'] == 0
    return dict(assignments_sha256=digest(m),observed_running_utc=j['seen_running_utc'],
        tasks=len(tasks),deliveries=len(rows),leads=10,specialists=30,challengers=10,
        applies_to='Dated assignments only. No aggregate performance score.',
        qualifying_sales_added=0,orders=0,replays=REPLAY,items=rows)

def replay():
    for rel in REPLAY:
        src, *args = rel.split()
        cmd=[sys.executable,'-B','-X','utf8','-I','-S',str(SPRINT/src),*args]
        r=subprocess.run(cmd,stdin=subprocess.DEVNULL,cwd=LAB,capture_output=True,timeout=130)
        if r.returncode:
            raise SystemExit(src+' failed '+r.stderr[-350:].decode('utf8',errors='replace'))
    print('Passed',len(REPLAY),'read-only replays')

if __name__ == '__main__':
    assert sys.version_info[:2] == (3,12) and __debug__
    assert len(sys.argv)==2 and sys.argv[1] in ('record','check','replay')
    data=check()
    encoded=(json.dumps(data,indent=1,ensure_ascii=True)+'\n').encode('utf8')
    if sys.argv[1]=='record':
        replay()
        assert check()==data
        with OUT.open('xb') as f:
            f.write(encoded)
    if sys.argv[1]=='replay':
        replay()
    assert OUT.read_bytes()==encoded
    print(data['deliveries'],'distinct notes,',data['tasks'],'team findings. SHA256',digest(OUT))
