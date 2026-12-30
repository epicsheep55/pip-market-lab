"""Offline check of selected contributors and receipts. No reliance on live agent counts."""
from pathlib import Path
import csv,json,hashlib,re
HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
BOARD=LAB.parents[1]
def check(condition,note='run proof failed'):
    if not condition:raise ValueError(note)
def sha(f):
    check(f==f.resolve() and f.is_relative_to(BOARD)and f.is_file()and f.stat().st_size>0)
    with f.open('rb')as p:return hashlib.file_digest(p,'sha256').hexdigest()
def verify():
    old=HERE/'Roles.csv';current=HERE/'Contributions.csv'
    check(sha(old)=='025da28632c2e4ba00f07e9510b79d944db4a4496832479df9798b4d348a9c52')
    check(sha(current)=='b6384836b774e9bf9778d10fcb5619c8cfba1281378618c97b3b73a9e977771a')
    tasks=set(re.findall('PIP-[0-9]{2,5}',' '.join((BOARD/k).read_text('utf8')for k in ['TASKS.md','TASKS-COMPLETE.md'])))
    for f,n in ((old,39),(current,43)):
        with f.open(encoding='utf8',newline='')as h:desc,*items=csv.reader(h)
        check(len(items)==n and len({row[0]for row in items})==24 and len({row[4]for row in items})==n)
        for contributor,role,task,scope,path,h in items:
            check(re.fullmatch(r'/root(?:/[a-zA-Z_0-9]+)*',contributor)and role and scope and task in tasks)
            check((LAB/path).resolve().is_relative_to(LAB)and sha(LAB/path)==h,path)
    for target in re.findall(r'\]\(([^)]+)\)',(HERE/'README.md').read_text('utf8')):
        check(sha((HERE/target).resolve()),target)
    for f in (LAB/'run01/receipt.json',LAB/'round2b/r01/receipt.json'):
        doc=json.loads(f.read_bytes())
        rows=doc.get('workers',doc.get('records'))
        overlap=min(t['end']for t in rows)-max(t['begin']for t in rows)
        check(overlap>0 and len(set(t['pid']for t in rows))==len(rows)==12)
        for t in rows:check(sha(f.parent/('arm-%02d.json'%t['worker']))==t['sha'])
    print('43 proof files on 24 contributor paths. First snapshot 39. Both 12-worker overlaps and all local report links verified.')
if __name__=='__main__':verify()
