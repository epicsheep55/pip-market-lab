"""Post-score instantaneous reverse checks and a separate audit of the saved signal marks."""
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from fractions import Fraction as F
from math import floor, ceil

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import independent as m


def baseline():
    assert json.loads((HERE/'Before.json').read_bytes())['sources']==m.inventory()
    after = json.loads((HERE/'After.json').read_bytes())
    assert all(m.digest(HERE/file)==checksum for file,checksum in after['digests'].items())
    return dict(previous=m.digest(HERE/'After.json'),method=m.digest(HERE/'supplement.py'))


def reverse(ref, mark, cut):
    """Treat fees as four independently rounded components. No account deposit refunded."""
    budget = floor(F(m.PRINCIPAL*(10_000-cut)*10**9,mark*10_000))
    provisional = floor(F(budget*10_000,10_000+sum(ref.fees)))
    charges = [ceil(F(provisional*b,10_000)) for b in ref.fees]
    after_fees = min(provisional,budget-sum(charges))
    lot = floor(F(ref.x*(after_fees-1),ref.y+after_fees-1))
    assert lot==m.acquire(ref,mark,cut)
    retained = after_fees+charges[0]
    after = m.View(ref.x-lot,ref.y+retained,ref.real+retained,ref.fees)
    guard = 2*m.network(mark)
    result = {}
    for key, snapshot in [('unchanged',ref),('post_purchase',after)]:
        receipt = m.sell(snapshot,lot,mark,cut)
        if isinstance(receipt,str):
            result[key] = dict(net_after_network=None,passed=None)
        else:
            result[key] = dict(net_after_network=receipt-guard,passed=receipt>=589_000+guard)
    return result


def marks(saved, states, prices, flags):
    """Reconstruct extra fields the first independent replay did not need to save."""
    extras = []
    for decision in saved['portfolios']:
        cut = decision['cut']
        for slot in decision['slots']:
            i = slot['rank']
            path = states[i]
            amt = m.acquire(path[0],prices[0],cut)
            j = slot['request']
            sale = slot['deadline']
            cutoff = 13 if j is None else j
            needed = [m.sell(path[n],amt,prices[n],cut) for n in range(1,cutoff+1)]
            absent = [n for n,value in enumerate(needed,1) if isinstance(value,str)]
            if decision['coverage']=='strict' and absent:
                absent = absent[:1]
            assert len(absent)==slot['gaps']
            signal_change = None if j is None else needed[j-1]-m.network(prices[j])-slot['basis']
            target = m.deposit(prices[0],flags[i],False) if decision['setup']=='new' else 0
            bridge = slot['locked'] - target
            assert bridge in [0,m.ceiling(754_475*prices[0],m.LAM)]
            first_gap = absent[0] if slot['outcome']=='missing_check' else (
                sale if slot['outcome']=='missing_sale' else None)
            extras.append(dict(coverage=decision['coverage'],policy=decision['policy'],setup=decision['setup'],
                               cut=cut,rank=i,signal_change=signal_change,missing_at=first_gap,
                               target=target,bridge=bridge))
    return extras


def run(label):
    original = baseline()
    seal = HERE/'SupplementSeal.json'
    if label=='seal':
        if not seal.exists():
            m.fixed(seal.name,dict(check=original,utc=datetime.now(UTC).isoformat()))
        assert json.loads(seal.read_bytes())['check']==original
        print('Supplement frozen')
        return
    assert label in ('late','opening') and json.loads(seal.read_bytes())['check']==original
    old = json.loads((HERE/(label+'.json')).read_bytes())['data']
    minute,stream,filters = m.public_reader(label)
    stats,states,flags,_ = m.select(stream)
    assert stats==old['counts'] and filters==old['filters']
    prices = [minute[300+60*k] for k in range(16)]
    rows = [dict(rank=i,cut=cut,**reverse(states[i][0],prices[0],cut))
            for cut in [75,150] for i in range(1,4)]
    extra = marks(old,states,prices,flags)
    checks = []
    for cut in [75,150]:
        counts = {}
        for rank,path in states.items():
            held = m.acquire(path[0],prices[0],cut)
            for j in range(1,16):
                quote = m.sell(path[j],held,prices[j],cut)
                key = quote if isinstance(quote,str) else 'usable'
                counts[key] = counts.get(key,0)+1
        checks.append(dict(cut=cut,summary=counts))
    assert original==baseline()
    m.fixed('Reverse-'+label+'.json',dict(seal=m.digest(seal),units='USD millionths',rows=rows))
    m.fixed('Extras-'+label+'.json',dict(seal=m.digest(seal),signals=extra,coverage=checks))
    print('Supplement complete',label)


if __name__=='__main__':
    try:
        run(sys.argv[1])
    except Exception as e:
        print('Supplement halted',type(e).__name__)
        frame = e.__traceback__
        while frame:
            print(Path(frame.tb_frame.f_code.co_filename).name,frame.tb_lineno)
            frame=frame.tb_next
        sys.exit(1)
