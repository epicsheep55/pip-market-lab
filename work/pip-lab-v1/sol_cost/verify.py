"""Reconcile the two separately sealed re-pricings and build the compact audit table."""
import sys,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from reprice import require,read,digest,put,edge,SHOW
def main():
    p='teams/sol_cost_review/'
    origin='2ee98f73f1b311c570111381481846041c9e269150b33decb3001f0da75f53a4'
    independent='302042901b0c05c64683e9d8e18fa4f4e775b9739cd00505adfe06a0afc1c554'
    read(p+'Seal.json','1af956ad44dab4894021a85ac81e37618967351f70bb8a59e73563ce741c73c1')
    result=json.loads(read('sol_cost/Attribution.json',origin))
    seal=json.loads(read('sol_cost/Seal.json',result['seal']))
    read('sol_cost/reprice.py',seal['spec']['source'])
    cells=json.loads(read('sol_cost/Cells.json',result['cell_digest']))
    second=json.loads(read(p+'Cells.json',independent))
    require(cells==second and len(cells)==6)
    lines=['# PIP-121 · All six matched paths','','Each row gives one fee per side in lamports and a one-way execution haircut in basis points. Results are microdollars, in pairs of all sales and all except the strongest sale at that cost. An em dash means there was no strictly positive value on this grid.','']
    tests=pairs=0
    for path,g in sorted(cells.items()):
        require(set(g)=={'0','5000','21000','50000'})
        r=result['results'][path]
        lines.extend(['## '+path,'',str(r['rows'])+' simulated exits.','',
                       '| Lamports | Last positive | First failure | '+' | '.join(f'{b} bp'for b in SHOW)+' |',
                       '|---:|---:|---:|'+''.join('---:|'for b in SHOW)])
        for f in sorted(g,key=int):
            v=g[f]
            require(all(len(x)==2 and all(type(y)is int for y in x)for x in v))
            stats=r['scenarios'][f]
            for i,k in enumerate(('all_sales','excluding_best')):
                require(edge([a[i]for a in v])==stats[k])
                tests+=1
            def val(q):return str(q)if q is not None else '—'
            def threshold(n):return ' / '.join(val(stats[k][n])for k in ('all_sales','excluding_best'))
            require(stats['examples']=={str(j):v[j]for j in SHOW})
            lines.append('| '+' | '.join([f,threshold('last_positive'),threshold('first_fail')]+[' / '.join(map(str,v[j]))for j in SHOW])+' |')
            pairs+=len(v)
        lines.append('')
    require(tests==48 and pairs==3624)
    dest=HERE/'Table.md'
    data=('\n'.join(lines)+'\n').encode()
    require(not dest.is_symlink())
    if not dest.exists():
        with dest.open('xb')as out:out.write(data)
    require(dest.read_bytes()==data)
    k=put('Comparison.json',dict(source=origin,external=independent,matching_pairs=pairs,verified_thresholds=tests,table=digest(data),script=digest(Path(__file__).read_bytes())))
    print('verified',pairs,tests,k)
if __name__=='__main__':main()
