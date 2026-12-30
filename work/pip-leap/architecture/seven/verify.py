"""Reproduce seven checks and both calendars using the supplied aggregate observations."""
import hashlib,json,sys
from pathlib import Path
from rule import *
HERE=Path(__file__).resolve().parent
PIN='60e1c2ef0ba4f1adaaf164eda8d75ba42da6717ea71c0c78fd54acefe3f3b708'
INPUT='4ba8115f80f00aec172190a17f8304d42ef58f6f30d4acc9e9ff1b956840aaf5'
RESULT='71c27ba8a39df693268c64e7a6b6de8b3c2ae4da363562412cf462bc0be7da0f'
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):
    need(p.is_file() and p.resolve()==p and p.stat().st_size<10000000)
    return p.read_bytes()
def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def bound(name,pin):
    b=read(HERE/name)
    need(sha(b)==pin,'pinned file changed')
    x=json.loads(b);need(canonical(x)==b)
    return x
def audit():
    proof=bound('Contract.json',PIN)
    for name,h in proof['terms']['files'].items():
        need(Path(name).name==name and sha(read(HERE/name))==h,'changed rule')
    row=bound('Close.json',INPUT);result=bound('Study.json',RESULT)
    need(row['lock']==result['lock']==PIN and result['source']==INPUT)
    summary=score(row['periods'])
    need(canonical(summary)==canonical(result['summary']),'summary')
    for g in summary['cases'].values():
        for s in g:
            a=s['all']
            need(sum(v['picked']for v in s['coins'].values())==sum(v['picked']for v in s['halves'])==a['picked'])
            need(sum(v['positive']for v in s['coins'].values())==a['positive'])
    return row['periods'],summary
if __name__=='__main__':
    rows,ans=audit()
    need(sha(read(HERE/'manifest.json'))==bound('Contract.json',PIN)['terms']['manifest'])
    for y in read(HERE/'SHA256SUMS.txt').decode().splitlines():
        h,n=y.split('  ',1)
        need(Path(n).name==n and sha(read(HERE/n))==h)
    print('Verified',len(rows),'dates.',len(rows)*7,'market summaries.')
    for i,c in enumerate(ans['cases']['20']):
        r=c['all']
        print(('First','Alternate')[i],r['picked'],'selections.',r['mean'],'percent after costs.',r['less_best'],'without the best.')
    print('Consistency',ans['consistent'],'| Historical illustration only.')
