"""Read only the two sealed PIP-222 result tables after both runs are complete."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import HERE,report,raw,encode,sha,check
from replay import KEYS
import csv,io,json,unittest

WIDTH={'Summary.csv':(0,),'Weekly.csv':(0,1),'Daily.csv':(0,1),'Sales.csv':(0,1,3)}

def parsed(f,b):
    r=csv.reader(io.StringIO(b.decode('utf8'),newline=''),strict=True)
    head=next(r)
    check(head==KEYS[f].split(','),'header '+f)
    data={}
    for row in r:
        check(len(row)==len(head),'row size '+f)
        k=tuple(row[i] for i in WIDTH[f])
        check(k not in data,'duplicate key '+f)
        data[k]=row
    return data

def same(f,a,b):
    x,y=parsed(f,a),parsed(f,b)
    check(len(x)>0 and x.keys()==y.keys(),'missing keys '+f)
    disagreements=[]
    count=0
    for k in sorted(x):
        for n,(i,j) in enumerate(zip(x[k],y[k],strict=True)):
            if i!=j:
                disagreements.append((f,k,KEYS[f].split(',')[n],i,j))
            count+=1
    return dict(own=sha(a),lead=sha(b),rows=len(x),fields=count,errors=len(disagreements),first=disagreements[:3])

def agreement(mypin):
    fp=raw(HERE/'Run.json')
    check(sha(fp)==mypin,'wrong own run')
    rec=json.loads(fp)
    for n,h in rec['outputs'].items():
        check(sha(raw(HERE/n))==h,'own data drift '+n)
    result={}
    for n in sorted(KEYS):
        result[n]=same(n,raw(HERE/n),raw(HERE.parent/n))
    out=dict(reviewer_run=mypin,checker=sha(raw(HERE/'compare.py')),
             lead_seal=rec['lead'],own_seal=rec['review'],counts=result,
             fields=sum(x['fields'] for x in result.values()),
             rows=sum(x['rows'] for x in result.values()),
             errors=sum(x['errors'] for x in result.values()))
    nm='Agreement.json' if out['errors']==0 else 'FirstDisagreement.json'
    print(nm,report(nm,encode(out)),out['rows'],out['fields'],out['errors'])
    if out['errors']:
        print([i['first'] for i in result.values() if i['errors']])
        raise ValueError('unresolved differences')

class TestMatch(unittest.TestCase):
    def test_a(self):
        file='Weekly.csv'
        head=(KEYS[file]+'\n').encode()
        r=b'early/20/all,2020-01-06,1,A B C D E F,A B\n'
        q=b'early/20/all,2020-01-13,0,A B C D E F,-\n'
        a=head+r+q
        self.assertEqual(same(file,a,(head+q+r).replace(b'\n',b'\r\n'))['errors'],0)
        self.assertEqual(same(file,a,a.replace(b',-\n',b',\n'))['errors'],1)
        for invalid in (a+r,head+q,head+q+b'a,b,c\n',a.replace(b'target',b'other')):
            with self.assertRaises(ValueError):
                same(file,a,invalid)

if __name__=='__main__':
    if len(sys.argv)==1:unittest.main()
    elif len(sys.argv)==2:agreement(sys.argv[1])
    else:raise ValueError('compare.py [reviewer run digest]')
