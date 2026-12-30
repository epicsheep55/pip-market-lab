"""Trace completed work, with distinct assignments for returning researchers. No running-worker counts."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import runpy
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
WORKSTREAMS={
    'execution':['crypto','route_roles','quote_chain'],
    'costs':['property','ticket'],
    'dataset':['rights'],
    'challenge':['stock_critic','desk_audit'],
    'opportunity':['reserves','energy'],
    'evidence50':['dependence'],
    'ideas':['stock_trial'],
    'visual':['portal_qa'],
    'robustness':['diversify'],
    'routing':['routes','intake','follow']
}

def collect():
    original=runpy.run_path(str(HERE/'team.py'))['collect']()
    assert original==json.loads((HERE/'Team.json').read_bytes())
    result=list(original['records'])
    agents={x['agent'] for x in result}
    assert len(result)==len(agents)==33
    teams={s.split('/')[2] for s in agents}
    assert teams==set(WORKSTREAMS)|{'validation'}
    for lead,folders in WORKSTREAMS.items():
        names={a.split('/')[-1] for a in agents if a.split('/')[2]==lead}
        for folder in folders:
            broot=HERE.parent/folder
            register=broot/'Owners.json'
            assert broot==broot.resolve() and register.is_file() and register.resolve()==register
            docs=json.loads(register.read_bytes())
            assert len(docs)==3 and {item['id'] for item in docs}==names
            for item in docs:
                f=broot/item['file']
                assert f.resolve()==f and f.is_relative_to(broot) and f.is_file()
                assert f.stat().st_size>0 and item['task'].strip()
                agent='/root/'+lead+('/'+item['id'] if item['id']!=lead else '')
                assert agent in agents
                result.append(dict(agent=agent, task=item['task'],file=f.relative_to(LAB).as_posix(),
                                   sha256=sha256(f.read_bytes()).hexdigest()))
    for k in ['task','file','sha256']:
        assert len({q[k] for q in result})==len(result)==84
    ids=[(LAB/r['file']).stat() for r in result]
    assert len({(s.st_dev,s.st_ino) for s in ids})==len(result)
    return dict(agents=len(agents),teams=len(teams),documents=len(result),
                scope='One selected contribution per assignee per tracked three-person workstream. Excludes operator files and solo checks.',
                jobs_by_team=dict(Counter(q['agent'].split('/')[2] for q in result)),
                records=result)

if __name__=='__main__':
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12) and __debug__
    assert sys.argv[1:] in ([],['seal'],['preview'])
    records=collect()
    proof=(json.dumps(records,sort_keys=True,indent=2,ensure_ascii=True)+'\n').encode()
    target=HERE/'Contributions.json'
    if sys.argv[1:]==['seal']:
        with target.open('xb') as f:f.write(proof)
    if sys.argv[1:]!=['preview']:assert target.read_bytes()==proof
    print(json.dumps({k:v for k,v in records.items()if k!='records'},sort_keys=True))
