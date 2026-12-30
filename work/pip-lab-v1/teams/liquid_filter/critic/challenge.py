"""Additional counterexamples and a bound, separate from the original receipt."""
from pathlib import Path
import sys,json,math
sys.path.insert(0,str(Path(__file__).resolve().parent))
from verify import HERE,sha,load,read_series,reconstruct,rank,disposition,evaluate

def probes():
    clean=(100.,100.,100.,100.,1000.,1.,True)
    absent=(0.,0.,0.,0.,0.,0.,False)
    names=list('GFEDCBA')
    bars={s:[clean]*400 for s in names}
    assert rank(names,360,bars)==sorted(names)
    bars['A'][360:]=[absent]*40
    assert rank(names,360,bars)==sorted(names)
    bars['G'][0]=absent
    assert rank(names,360,bars) is None
    rows=[clean]*100
    rows[1]=absent
    first=disposition(0,rows)
    rows[19]=absent
    second=disposition(6,rows)
    rows[19]=clean
    rows[8]=(70.,75.,68.,70.,100.,1.,True)
    third=disposition(6,rows)
    assert first==('no_entry',1,None) and second==('unpriced',19,None) and third==('stop',8,.7)
    rows=[clean]*100
    rows[13]=(100.,101.,20.,40.,100.,1.,True)
    assert disposition(0,rows)==('time',13,1.)
    assert [j for j in range(6,22,6) if j>disposition(0,rows)[1]]==[18]
    return ['symbol tie','ignore decision date','missing nonwinner blocks rank','missing entry',
            'missing exit unresolved','opening gap stop','exit hour low ignored','slot remains busy']

def main():
    expected='a797fcea04acedf0579a381a86a5cfde38e05a49a0bc22af38a0bc005ee19bc9'
    receipt=(HERE/'Independent.json').read_bytes()
    assert sha(receipt)==expected
    source=json.loads(receipt)
    assert sha((HERE/'verify.py').read_bytes())==source['checker']
    result=dict(baseline=expected,code=sha(Path(__file__).read_bytes()),probes=probes(),windows={})
    protocol=load('protocol.json')['data']
    books=load('run01/arm-06.json')['books']
    for group in ['majors','solana']:
        t0,bars,decisions=read_series(group,protocol)
        for phase in ['validation','later']:
            label=group+' '+phase
            evidence=source['windows'][label]
            selection=evidence['selection']
            closed={v['scenario']:reconstruct(v,bars,decisions,t0)[0] for v in books[group]['outcomes']
                    if v['phase']==phase and v['scenario'] in ('standard','stress')}
            assert all('net' in r for cases in closed.values() for r in cases)
            accepted=[x['num'] for x in selection if x['admitted'] is True]
            unranked=[x['num'] for x in selection if x['admitted'] is None]
            rows=closed['standard']
            base=sum(rows[i-1]['net'] for i in accepted)
            uncertain=[rows[i-1]['net'] for i in unranked]
            bound=base+sum(max(0,v) for v in uncertain)
            assert bound<0 and len(accepted)+len(uncertain)<100
            mismatch=evidence['stress_mismatch']
            prefix=closed['stress'][:mismatch[0]-1] if mismatch else closed['stress']
            prefix_stats=evaluate(prefix)
            assert not prefix_stats['failed_budget']
            raw=evidence['paths']['all']['stress']
            differ=[]
            for i,row in enumerate(rows,1):
                full=math.floor(row['size']*row['ratio'])
                display=math.floor(row['size']*round(row['ratio'],12))
                if full!=display:
                    differ.append(dict(num=i,full=full,display=display))
            causes={}
            for i in unranked:
                hour=rows[i-1]['decision']
                boundary=hour//24*24
                gaps={s:[t0+3600*k for k in range(boundary-360,boundary) if not bars[s][k][6]]
                      for s in decisions[hour][1]}
                causes[i]={s:r for s,r in gaps.items() if r}
                assert causes[i]
            result['windows'][label]=dict(known=base,positive_unranked=sum(max(0,v) for v in uncertain),
                standard_upper_bound=bound,maximum_possible_count=len(accepted)+len(uncertain),
                lower_bound=base+sum(min(0,v) for v in uncertain),stress_prefix=prefix_stats,
                exact_stress_matching_rows_arithmetic_only=raw['known'],
                omit_mismatches_would_breach=raw['failed_budget'],gross_differences=differ,
                missing_rank_inputs=causes)
            print(label,base,bound,len(prefix),prefix_stats['known'],differ,sorted({s for c in causes.values() for s in c}))
    blob=(json.dumps(result,indent=2,sort_keys=True)+'\n').encode('ascii')
    path=HERE/'Challenge.json'
    if sys.argv[1:]==['--record']:
        with path.open('xb') as f:
            f.write(blob)
    else:
        assert path.read_bytes()==blob
    print(sha(blob))

if __name__=='__main__':
    main()
