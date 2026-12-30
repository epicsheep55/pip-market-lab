"""Verify pinned data, calculations, links and independent evidence. No product imports."""
from pathlib import Path
from collections import Counter
import hashlib,json,re,sys

ROOT=Path(__file__).resolve().parent
LAB=ROOT.parents[1]
def raw(name):
    p=ROOT/name
    assert p.resolve()==p and p.is_file()
    return p.read_bytes()
def get(name):return json.loads(raw(name))
def sha(name):return hashlib.sha256(raw(name)).hexdigest()


def verify():
    assert sys.flags.no_site and sys.flags.isolated and __debug__ and sys.version_info[:2]==(3,12)
    pinned={'Inputs.json':'aa5224b5fa29d76d2b28216b05e83a346acc1ec581c884c84f08b905b696e278',
        'Rejected-A.json':'b10990e32d63651382a50486c312764e01358610f4c7a34915be2a91615743a2',
        'Design-B.json':'6de0ccb6c6d54f2ea02b9c57d4f6c54390a792e330cc637f4848f4463b1ff451',
        'Passive-B.json':'a7219f47b5d195a4a70709374dba68ff68535233fbb8f7edfe3809662e680dd7',
        'critic/Cases.json':'8f9a1a99cbc1c889696be8c748ff3f3475f725b25b942e404f3776838f8f668f',
        'critic/Observer.json':'ce056c688e12581f90686efc5350c38fbb6dbf8cea58e5a61415e80d85c99b0e'}
    for name,digest in pinned.items():assert sha(name)==digest,name
    plan=get('Inputs.json')
    assert sha('Plan-A.md')==plan['declaration'] and sha('pin.py')==plan['loader']
    for name,h in plan['files'].items():
        assert sha(LAB/'pool_proof/review/scratch'/(name+'.py'))==h
    for name,h in get('Design-B.json').items():assert sha(name)==h
    a,b,critic,observer=map(get,('Rejected-A.json','Passive-B.json','critic/Cases.json','critic/Observer.json'))
    assert a['experiment']==sha('trial_a.py') and a['fixture']==sha('harness.py')
    assert a['source_diff']==sha('Rejected-A.diff') and b['observer']==sha('trial_b.py')
    lost,reduced=[],[]
    for k,v in a['pairs'].items():
        old,new=v['base'],v['A']
        assert new['backup_start']==old['backup_start']<=1
        if new['returned_at'] is not None:assert new['returned_at']<=max(new['budget'],0)+1e-8
        if any(old[q] and not new[q] for q in ('issuer_warning','rug_warning')):lost.append(k)
        if new['issuer_left']<old['issuer_left']:reduced.append(k)
    assert sorted(a['lost_warning'])==lost and sorted(a['shorter_issuer_budget'])==reduced
    assert (len(a['pairs']),len(lost),len(reduced))==(52,20,44)
    counts=Counter(v['label'] for v in b['grid'])
    assert len(b['paired_challenges'])==66
    assert len({tuple(row[k] for k in ('age','n','verification','already_spent','event')) for row in b['grid']})==192
    assert (len(b['grid']),counts['late matched rows'],counts['no matched addition'])==(192,12,8)
    assert sum(bool(row.get('would_meet_sale_test')) for row in b['grid'])==6
    assert observer['added_wait']==observer['real_requests']==0 and observer['immutable'] is True
    assert len(critic['cases'])==23 and len(observer['cases'])==22
    assert observer['script']==sha('critic/observe.py')
    for name,h in observer['pins'].items():assert sha('critic/'+name)==h
    valid=[v for v in observer['cases'].values() if v['status']=='measured']
    assert len(valid)==9 and sum(bool(v['newly_matched_fresh']) for v in valid)==7
    assert sum(bool(v['warning_now']) for v in valid)==2
    files={}
    for folder in (ROOT,ROOT/'critic'):
        for p in folder.iterdir():
            if not p.is_file() or p.name=='Receipt.json':continue
            name=p.relative_to(ROOT).as_posix()
            files[name]=sha(name)
            if p.suffix=='.md':
                for link in re.findall(r'\]\(([^)]+)\)',p.read_text(encoding='utf8')):
                    path,_,anchor=link.partition('#L')
                    dest=(p.parent/path).resolve()
                    assert dest.is_relative_to(LAB) and (dest.exists() or dest==ROOT/'Receipt.json'),link
                    if anchor:assert 0<int(anchor)<=len(dest.read_bytes().splitlines())
    return dict(scope='Synthetic fixtures only. No workflow or admission change.',
       decision='HOLD',first=dict(pairs=52,lost_flags=20,less_issuer_time=44),
       second=dict(grid=192,observed_additions=12,comparable_no_additions=8,unresolved=172,
                   seller_condition_only=6,other_controls=66),
       independent=dict(first=23,second=22,comparable=9,newly_adverse=2),sha256=files)


if __name__=='__main__':
    assert sys.argv[1:] in ([],['--record'])
    b=(json.dumps(verify(),sort_keys=True,indent=2)+'\n').encode()
    if sys.argv[1:]:
        with (ROOT/'Receipt.json').open('xb') as f:f.write(b)
    assert raw('Receipt.json')==b
    print('Verified hold',sha('Receipt.json'))
