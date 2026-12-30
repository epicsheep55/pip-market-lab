"""Attribute the stock news and market clock studies without equating receipts with uptime."""
from pathlib import Path
import hashlib, json, sys
HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
LAB = HERE.parents[1]
LEADS = ["evidence50","execution","costs","robustness","ideas","routing","opportunity","validation","dataset","visual","challenge"]
OWNERS = ["controls","stop_gap","reversal","peer_drop","residual","barriers","months","overlap","coverage","precision","reference"]
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def require(ok):
    if not ok:
        raise ValueError('Contribution mismatch')
def collect():
    previous = LAB/'world33/operator/Team.json'
    book = json.loads(previous.read_bytes())
    eligible = {v['agent'] for v in book['records']}
    result = []
    for lead, peer in zip(LEADS,OWNERS,strict=True):
        d = BASE/('desks33/windows' if lead=='validation' else 'news33/'+lead)
        roles = json.loads((d/'Owners.json').read_bytes())
        require(len(roles)==3 and {r['id'] for r in roles}=={lead,peer,'critic'})
        for r in roles:
            worker = '/root/'+lead+('' if r['id']==lead else '/'+r['id'])
            path = (d/r['file']).resolve()
            require(path.is_relative_to(d) and path.is_file() and path.stat().st_size and r['task'].strip())
            result.append(dict(agent=worker,task=r['task'],file=path.relative_to(BASE).as_posix(),sha256=digest(path)))
    require({v['agent'] for v in result}==eligible and len(result)==33)
    for k in ('agent','task','file','sha256'):
        require(len({v[k] for v in result})==33)
    return dict(prior=digest(previous),agents=33,teams=11,selected_files_this_round=len(result),
                includes_prior_rounds=False,records=result)
if __name__=='__main__':
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    out = (json.dumps(collect(),sort_keys=True,indent=2,ensure_ascii=True)+'\n').encode()
    path = HERE/'Team.json'
    if sys.argv[1:]==['seal']:
        with path.open('xb') as f:
            f.write(out)
    require(path.read_bytes()==out)
    print('33 returning contributors, 11 teams, 33 distinct documents, task descriptions and file hashes.',digest(path))
