"""Exercise the independent replay against the frozen routines using made-up price paths."""
from pathlib import Path
import sys,struct,json
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from corrections import c,sha,PIN
from shadow import Series,SLOTS,TOTAL,SYMBOLS,first_last_conflicts,CASES,DATES

assert first_last_conflicts({(SYMBOLS[2],'2018-01'):(0,10999),(SYMBOLS[2],'2018-02'):(10000,20000)})==[(SYMBOLS[2],'2018-01','2018-02',1000)]
assert first_last_conflicts({(SYMBOLS[2],'2018-01'):(0,9999),(SYMBOLS[2],'2018-02'):(10000,20000)})==[]
st=struct.Struct('<7d')
raw=bytearray(TOTAL*7*st.size)
for j in range(7):
    for i in range(TOTAL):
        if (j,i) in [(6,745),(2,1250)] or (i in [10781,15353] and j in (0,1,2,3,4,5,6)):continue
        price=10000+1200*j+(j+1)*((i-528)%480)
        low=price if i%251 else round(price*0.85,2)
        st.pack_into(raw,st.size*(TOTAL*j+i),price,price,low,price,1000,10,590)

independent=Series(raw)
picks,coverage=independent.signals()
reference=c.Tape.__new__(c.Tape)
reference.body=raw
canonical={10:[],13:[]}
for i in SLOTS:
    fv=[]
    for j in range(7):
        data=memoryview(raw)[st.size*(TOTAL*j+i-168):st.size*(TOTAL*j+i)]
        fv.append(c.rules.row(list(st.iter_unpack(data))))
    for a in canonical:
        canonical[a].append([i,c.pick(a,fv,None)])
assert picks==canonical
events={}
sales=0
cases=0
for a in (13,10):
    result=independent.replay(a,picks)
    for group in ['all','years','monthly']:
        for own in result[group]:
            recorded=c.path(reference,canonical[a],a,own['start'],own['end'],own['delay'],(own['cost'],*CASES[own['cost']]),own['period'])
            assert json.loads(json.dumps(recorded))==own,[(k,str(v)[:80],str(own[k])[:80])for k,v in recorded.items()if v!=own[k]]
            sales+=own['n']
            cases+=1
            for k,v in own['audit'].items():events[k]=events.get(k,0)+v
assert cases==112 and sales>0 and all(events.get(k,0)>0 for k in ['no_entry','held','stop','time','late','unpriced'])
report=dict(scope='Artificial 7 by 17,520 hourly observations only. No real observation, price file or result read.',
            protocol=PIN,symbols=SYMBOLS,arms=[13,10],decisions_compared=len(SLOTS)*2,scenario_comparisons=cases,
            sales_with_repetitions=sales,counters_with_repetitions=events,monthly_boundaries_checked=2,
            shadow_sha256=sha((HERE/'shadow.py').read_bytes()),test_sha256=sha(Path(__file__).read_bytes()),
            artificial_tape_sha256=sha(raw))
out=(json.dumps(report,indent=2)+'\n').encode()
target=HERE/'demo.json'
if target.exists():assert target.read_bytes()==out
else:
    with target.open('xb') as f:f.write(out)
print(report,sha(out))
