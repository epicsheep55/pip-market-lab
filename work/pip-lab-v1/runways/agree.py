"""Check individual rows and reconstruct aggregate support in a separate direction."""
from pathlib import Path
from decimal import Decimal as D
from collections import defaultdict
from itertools import zip_longest
import sys,csv,json,hashlib
F=Path(__file__).resolve().parent
def must(x,why):
    if not x:raise ValueError(why)
def source(p,s):
    raw=p.read_bytes()
    must(hashlib.sha256(raw).hexdigest()==s,'file changed')
    return raw.decode('ascii')
def read(s):
    rows={}
    reader=csv.reader(s.splitlines())
    header=next(reader)
    must(header=='strategy cost path years spend saving start removed principal capital exhaustion contributions both'.split(),'fields')
    for row in reader:
        must(len(row)==13 and tuple(row[:7]) not in rows,'record')
        rows[tuple(row[:7])]=tuple(row[7:9])+tuple(D(x)if x else None for x in row[9:])
    must(len(rows)==52800,'cohorts')
    return rows
def main():
    must(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__ and sys.version_info[:2]==(3,12),'Python 3.12')
    pins={'primary':'55a4eb6b64fa7f051901060620dbe9a303253459cc79efefdafff02969a66cfc',
        'reference':'ba01f7b1286f3d982de1170d99897e48c4c3e83cdf58a176abac39d68dfb53e8',
        'summary':'f15f95c8650d42b1e44f19fd0582ebe4f4311d3fc70e322444995ad730d698be'}
    a=read(source(F/'Cases.csv',pins['primary']))
    b=read(source(F.parent/'teams/runway_ledger/Reference.csv',pins['reference']))
    must(a==b,'ledgers diverge')
    t=json.loads(source(F/'Summary.json',pins['summary']))
    check=defaultdict(dict)
    for key,r in b.items():check['|'.join(key[:6])][int(key[6])]=r
    must(set(t['grid'])==set(check)and len(check)==800,'key')
    count=0
    for key,starts in check.items():
        seq=sorted(starts)
        gap=sum(map(int,key.split('|')[3:5]))
        for window,s in t['grid'][key].items():
            yy=[y for y in seq if {'late':y>=1958,'common':y<=1974,'separate':(y-1928)%gap==0,'all':True}[window]]
            n=len(yy)
            must(n==s['n']and yy[0]==s['first']and yy[-1]==s['last'],'scope')
            c=sorted(starts[y][2] for y in yy)[(n-1)//2]
            must(int(round(100*c))==s['cap'],'capital median')
            count+=4
            for j,f in enumerate(('exhaustion','contributions','both'),3):
                vals=[starts[y][j]for y in yy]
                pos=sorted(v or 0 for v in vals)
                u=s[f]
                must([pos[0],pos[-1]]==u['minmax'] and sum(v is None for v in vals)==u['nulls'],'range')
                must([pos[(q*n-1)//4]for q in (1,2,3)]==u['q'],'quartile')
                must([sum(v>=400000-money for v in pos)for money in [0,100000,200000]]==u['full'],'coverage')
                count+=9
    must(count==99200,'summary coverage')
    q=dict(task='PIP-283',code=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),pins=pins,
        rows=len(a),fields=len(a)*13,monthly_ceilings=len(a)*3,summary_checks=count,matched=True)
    value=(json.dumps(q,indent=1,sort_keys=True)+'\n').encode()
    out=F/'Agreement.json'
    if not out.exists():
        with out.open('xb')as buf:buf.write(value)
    must(out.read_bytes()==value,'change')
    print(len(a),count,hashlib.sha256(value).hexdigest())
if __name__=='__main__':main()
