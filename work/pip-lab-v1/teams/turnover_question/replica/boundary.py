"""Independent guard against a rounded turnover test and a later-data leak."""
from compute import *
from fractions import Fraction

def check(record):
    seal=require_seal()
    receipt=json.loads(read(HERE/'Independent.json'))
    equal(seal,receipt['freeze'],'frozen independent engine')
    equal(digest(read(HERE/'Decisions.csv')),receipt['files']['Decisions.csv'],'timestamp ledger')
    seen=set()
    totals=Counter()
    closest=None
    tapes={k:Tape(k) for k in DATES}
    with (HERE/'Decisions.csv').open(encoding='ascii',newline='') as f:
        for row in csv.DictReader(f):
            group=row['group']
            second=int(row['time'])
            if (group,second) in seen:
                continue
            seen.add((group,second))
            if not row['winner']:continue
            tape=tapes[group]
            t,sub=divmod(second-tape.epoch,3600)
            equal(sub,0,'hour alignment')
            key=row['winner']
            q=tape.bars[key][3]
            # Fractions of stored binary values. Price-source decimal precision is a separate issue.
            six=sum(Fraction(v) for v in q[t-6:t])
            older=sum(Fraction(v) for v in q[t-30:t-6])
            equal(4*six<older,bool(int(row['weak'])),'exact binary turnover sign')
            totals['signals']+=1
            totals['weak']+=int(4*six<older)
            totals['ties']+=int(4*six==older)
            candidate=(float(abs(4*six/older-1)),group,key,second)
            if closest is None or candidate<closest:closest=candidate
            # Remove all current and subsequent bars, retaining the latest complete hour.
            last_week={s:tuple(a[t-168:t] for a in columns) for s,columns in tape.bars.items()}
            equal(ranking(last_week,168),tape.signals[t],'time cutoff')
            totals['prefix_rechecks']+=1
    data=dict(parent=receipt['freeze'],code=digest(read(HERE/'boundary.py')),grids=len(seen),counts=dict(totals),
          smallest_relative_distance=closest,scope='Unweighted count before occupancy. Exact fractions of stored binary volumes.')
    print(publish('Boundary.json',encode(data),record),data)

if __name__=='__main__':check(sys.argv[1:]==['record'])

