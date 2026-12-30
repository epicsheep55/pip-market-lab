"""Compare the lead's nine synthetic snapshots at two rotations to the pinned independent logic."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from audit import *
from invented import WIDTHS,CASES,snapshot
def decode(d,title,rotation):
    quotes=tuple((q.venue,q.pair,q.at,q.bid,q.ask,q.buy_depth,q.sell_depth,q.volume)for q in d['quotes'])
    catalog={k:(m.asset,m.group,m.denomination,m.minimum,m.enabled) for k,m in d['catalog'].items()}
    providers={k:(m.slots,m.blocked_until,m.denied)for k,m in d['providers'].items()}
    return Case(title,quotes,catalog,providers,d['now'],d['ticket'],d['capacity'],d['last'].copy(),rotation)
def bind(c):
    return stamp(binary([c.tag,c.rows,sorted(c.catalog.items()),sorted(c.providers.items()),c.now,c.ticket,c.capacity,c.last,c.turn]))
def verify(tag):
    assert tag.isalnum()
    verified=pins('Preflight.json','audit.py','benchmark.py','../screen.py','../invented.py')
    assert WIDTHS==(1000,5000,20000) and CASES==('dense','noisy','large')
    sealed()
    output=[]
    for n in WIDTHS:
        for problem in CASES:
            d=snapshot(n,problem)
            for turn in (0,7):
                label=f'{n}-{problem}-{turn}'
                c=decode(d,label,turn)
                assert len(c.rows)==n
                data_pin=bind(c)
                reference=choose(c)
                strict(c,reference)
                result=primary.screen(**d,turn=turn)
                assert data_pin==bind(decode(d,label,turn))
                matches=binary(reference)==binary(result)
                output.append(dict(size=n,condition=problem,turn=turn,data=data_pin,match=matches,
                                  expected=stamp(binary(reference)),actual=stamp(binary(result)),counts=reference['counts'],
                                  rejects=reference['rejects'],used=reference['used']))
                if not matches:output[-1]['error']=[reference,result]
    assert pins(*verified)==verified
    errors=sum(not v['match'] for v in output)
    receipt=dict(sources=verified,entries=output,comparisons=len(output),errors=errors,
                 rows=sum(r['size']for r in output))
    print('Benchmark',save(here/f'Benchmark-{tag}.json',receipt),len(output),'mismatches',errors,receipt['rows'],'row visits')
    assert not errors
    for r in output:
        if r['turn']==0:print(r['size'],r['condition'],r['counts'])
if __name__=='__main__':
    assert __debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)
    verify(sys.argv[1])
