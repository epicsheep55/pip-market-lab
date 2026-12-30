"""Post-score intersection only. No prices, identifiers, amounts or event data leave memory."""
from collections import Counter, defaultdict
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from independent import fixed, digest, inventory, rank
from source import EARLY, public_reader


def membership(events, origin, canon):
    buckets, deals = defaultdict(lambda:[set() for _ in range(5)]), defaultdict(set)
    binding = {}
    for t,d in events:
        elapsed = t.ts-origin
        if elapsed>=300:
            break
        if canon(t,d)!='kept':
            continue
        assert elapsed>=0
        buckets[t.pool][elapsed//60].add(t.slot)
        deals[t.pool].add((t.slot,t.idx))
        binding[t.pool] = t.mint
    top, diagnostics = rank(buckets,deals,binding)
    return set(top), {binding[p] for p in top}, diagnostics


def compare():
    assert inventory()==json.loads((HERE/'Before.json').read_bytes())['sources']
    # Authenticate the late projection and consume only the five-minute roster.
    _, records, _ = public_reader('late')
    import collect
    assert collect.past.ROWS['d']==[21]
    inputs = ((event,detail) for _,event,detail,_ in records)
    late_p, late_m, late_state = membership(inputs,collect.past.START,collect.past.canon)
    inputs.close()
    records.close()
    del inputs, records
    # The opening projection rewrites shared tables. Do not read late data after this point.
    sys.path.insert(0,str(EARLY))
    import revised
    m = revised.base
    assert m.encode(revised.design())==(EARLY/'Design-2.json').read_bytes()
    assert m.p.table.ROWS['d']==[0]
    counts = Counter()
    batch = m.join(m.rows('o',counts),m.rows('d',counts),counts)
    early_p, early_m, early_state = membership(batch,m.START,m.canon)
    batch.close()
    for label,now in [('opening',early_state),('late',late_state)]:
        prior = json.loads((HERE/(label+'.json')).read_bytes())['data']['counts']
        assert {k:prior[k] for k in now}==now
    assert len(late_p)==len(early_p)==len(late_m)==len(early_m)==3
    aggregate = dict(selections=6,shared_pools=len(late_p & early_p),shared_assets=len(late_m & early_m),
                     distinct_pools=len(late_p | early_p),distinct_assets=len(late_m | early_m))
    fixed('Overlap.json',dict(aggregate=aggregate,source=digest(HERE/'identity_check.py'),
                              original=digest(HERE/'After.json')))
    print('Membership counts reconciled')


if __name__=='__main__':
    try:
        compare()
    except Exception as error:
        print('Membership test stopped',type(error).__name__)
        frame = error.__traceback__
        while frame:
            print(Path(frame.tb_frame.f_code.co_filename).name,frame.tb_lineno)
            frame=frame.tb_next
        sys.exit(1)
