"""Descriptive decomposition on complete identical quantities only. Never acquires prices."""
import hashlib,sys,json,csv,io
from collections import defaultdict
from pathlib import Path
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__ and sys.version_info[:2]==(3,12)
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
def pin(path):
    assert path==path.resolve() and path.is_file() and path.is_relative_to(LAB)
    return hashlib.sha256(path.read_bytes()).hexdigest()
def complete(file):
    src=LAB/'router_clock'/file
    doc=json.loads(src.read_bytes())
    table=src.with_suffix('.csv')
    assert pin(table)==doc['rows']
    lines=defaultdict(dict)
    for r in csv.DictReader(io.StringIO(table.read_text(encoding='ascii')),strict=True):
        if r['asset']=='WSOL':continue
        assert r['asset'] in ('JUP','RAY','PYTH')
        key=(int(r['delay']),r['units'],r['asset'],int(r['start']))
        assert r['proceeds']not in lines[key]
        lines[key][r['proceeds']]=r
    samples=defaultdict(list)
    for (delay,units,name,i),pair in lines.items():
        assert set(pair)=={'minimum','expected'}
        low,high=pair['minimum'],pair['expected']
        for field in 'summary asset acquired original_cost immediate_ms buy_to_sell_ms sale_to_sale_ms'.split():
            assert low[field]==high[field]
        if low['summary']!='complete':continue
        assert int(low['acquired'])>0 and int(low['original_cost'])==620000
        for field in ('immediate_received','delayed_received'):
            assert 0<int(low[field])<=int(high[field])
        for label,r in pair.items():
            start=int(r['immediate_received'])-620000
            movement=int(r['delayed_received'])-int(r['immediate_received'])
            net=int(r['standard'])
            assert int(r['change'])==movement
            assert net==start+movement-6200
            samples[delay,units,label].append((start,movement,net))
    out={}
    for key,g in doc['groups'].items():
        h,units,price=key.split('.')
        g=g['noncontrol']
        a=samples[int(h),units,price]
        n=len(a)
        base=g['both_priced_net']['standard']
        assert n==base['n']==g['complete']
        st=sum(t[0]for t in a)
        move=sum(t[1]for t in a)
        net=sum(t[2]for t in a)
        wins=sum(t[2]>0 for t in a)
        gain=sum(t[2]>-6200 for t in a)
        if n:
            assert net==base['total'] and move==g['immediate_vs_delayed']['total']and wins==base['positive']
        else:assert base['total']is None
        restored=sum(-6200<t[2]<=0 for t in a)
        assert gain==wins+restored
        out[key]=dict(planned=g['planned'],complete=n,incomplete=g['planned']-n,
            after=wins,before=gain,restored=restored,immediate=st if n else None,waiting=move if n else None,
            net=net if n else None,fees=6200*n if n else None)
    return out
if __name__=='__main__':
    cmd,*keys=sys.argv[1:]
    if cmd=='test':
        assert not keys
        print(len(complete('Preview-21.json')),'preliminary comparisons balance')
    else:
        assert cmd in ('save','verify') and len(keys)==2
        names=[LAB/'router_clock/Final-22.json',LAB/'teams/new_route_review/Final-agreement.json']
        assert keys==list(map(pin,names))
        report=dict(pins=keys,code=pin(HERE/'zero.py'),plan=pin(HERE/'Question.md'),counts=complete('Final-22.json'))
        data=(json.dumps(report,sort_keys=True,indent=2)+'\n').encode('ascii')
        f=HERE/'Network.json'
        if cmd=='save':
            with f.open('xb')as s:s.write(data)
        assert f.read_bytes()==data
        print(pin(f))
        for k,row in sorted(report['counts'].items()):print(k,*row.values())
