"""Inventory public research evidence at board cutoffs after the third handoff."""
import hashlib,json,re,sys
from pathlib import Path
from urllib.parse import unquote,urlsplit
from datetime import datetime

HOME=Path(__file__).resolve().parent
LAB=HOME.parents[1]
ROOT=LAB.parents[1]
H=lambda b:hashlib.sha256(b).hexdigest()


def require(condition):
    if not condition:raise ValueError('rejected handoff input')


def read(p):
    require(p==p.resolve() and p.is_relative_to(ROOT) and p.is_file())
    here=p
    while here!=ROOT:
        require(not here.is_symlink() and not here.is_junction())
        here=here.parent
    return p.read_bytes()


def distinct(pairs):
    d=dict(pairs)
    require(len(d)==len(pairs))
    return d


def refs(text):
    entries=[]
    found=set()
    targets=re.findall(r'\[([^\[\]]*)\]\(([^()\r\n]+)\)',text)
    require(len(targets)==text.count(']('))
    for label,href in targets:
        require(label and href==href.strip() and not any(ord(c)<32 or ord(c)==127 for c in href))
        u=urlsplit(href)
        require(not u.scheme and not u.netloc)
        q=unquote(u.path,errors='strict')
        require(q.startswith(('work/pip-lab-v1/','outputs/Pip-')))
        require(not set('\\:%?#*<>"|').intersection(q))
        require(not any(ord(c)<32 or ord(c)==127 for c in q))
        require(all(t and t not in ('.','..') and t.strip()==t and not t.endswith('.') for t in q.split('/')))
        require(Path(q).as_posix()==q and not any(t.startswith('.') or t.lower()in('crypto_consensus','runtime','backup','secrets')for t in Path(q).parts))
        if q.casefold() in found:
            require(q in {x['path'] for x in entries})
            continue
        found.add(q.casefold())
        entries.append({'path':q,'sha256':H(read(ROOT/q))})
    require(len(entries)>=2)
    return entries


def collect(n):
    require(type(n)is int and 97<=n<=150)
    hashes=[]
    events={}
    for i in range(61,n+1):
        b=read(LAB/f'ops/decision-{i:03d}.json')
        hashes.append(H(b))
        raw=json.loads(b,object_pairs_hook=distinct)
        require(type(raw['closed'])is dict)
        stamp=raw['stamp']
        require(datetime.strptime(stamp,'%Y-%m-%d %H:%M UTC').strftime('%Y-%m-%d %H:%M UTC')==stamp)
        for task,t in raw['closed'].items():
            require(re.fullmatch(r'PIP-[1-9][0-9]{1,2}',task) and task not in events)
            events[task]=dict(id=task,receipt=i,stamp=stamp,evidence=refs(t))
    result=dict(base=60,through=n,receipts=hashes,closed=sorted(events.values(),key=lambda r:int(r['id'][4:])))
    if n==97:require(len(events)==27)
    else:
        first=json.loads(read(HOME/'Release-097.json'),object_pairs_hook=distinct)
        require(first==collect(97))
        require(first['receipts']==hashes[:37] and all(events[r['id']]==r for r in first['closed']))
    return result


def main(n):
    require(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    out=collect(n)
    p=HOME/f'Release-{n:03d}.json'
    data=(json.dumps(out,sort_keys=True,indent=2)+'\n').encode()
    if not p.exists():
        require(p==p.resolve())
        with p.open('xb')as f:f.write(data)
    require(read(p)==data)
    print(n,H(data),len(out['closed']),len({e['path']for r in out['closed']for e in r['evidence']}))
if __name__=='__main__':main(int(sys.argv[1]))
