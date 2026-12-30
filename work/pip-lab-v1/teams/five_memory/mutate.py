"""Replace every timestamp at and after each paper decision by two adversarial price paths."""
from pathlib import Path
from collections import Counter
import sys, json, csv
from itertools import chain
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import replay as r
import score

def experiment():
    data = score.inputs()
    _, proof, rules = r.load()
    mood = dict((int(t),int(v)) for t,v in list(csv.reader(r.pinned(
        r.ROOT/'teams/mood/daily.csv',proof['mood']).decode('ascii').splitlines()))[1:])
    results = {}
    for g in ('majors','solana'):
        tape = r.Tape(g,proof['sources'][g])
        features = {}
        for a in range(1,13):
            prior = []
            for stage in r.STAGES:
                key = f'{g}/{a:02}/{stage}'
                d = data[key]
                cash = r.START
                audit = Counter()
                for e in d['events']:
                    t = e['decision']
                    k = (t-tape.start)//3600
                    u = (k-168)//6
                    i, prev_mood, published = tape.features[u]
                    r.need(k == i and prev_mood == mood.get(t//86400*86400-86400))
                    wager = min(620000, (min(820000, cash//10)-6200)//10000*10000)
                    r.need(wager == e['size'] and all(x['observed'] < t for x in prior))
                    actual_gate = e['gate']
                    history = [x for x in prior if x['size']==wager][-5:]
                    leaked = []
                    for sign in (1,-1):
                        # All future OHLC prices are replaced for every market, including missing cells.
                        def world(s,when):
                            if when < t:
                                return tape.bar(s,when)
                            p = float((s+1)*1000000)
                            if when > t+r.HOUR:
                                p *= 2 if sign>0 else .3
                            return (p,p*1.001,p*.999,p,1e6,1000,5e5)
                        if (t, sign) not in features:
                            rows = [rules.row([world(j,t-i*r.HOUR) for i in range(168,0,-1)])
                                    for j in range(len(tape.names))]
                            r.need([None if v is None else list(v) for v in rows] == published)
                            features[t,sign] = rows
                        symbol = rules.pick(a,features[t,sign],tape.names,prev_mood)
                        r.need(symbol is not None and tape.names[symbol] == e['symbol'])
                        # No original prior outcome is supplied to the classifier. Recompute from raw bars.
                        def reprice(x):
                            c = {k:x[k] for k in ('arm','group','size','decision','symbol')}
                            return r.priced(world,c,tape.names.index(c['symbol']),rules.HOLD[a-1])
                        rebuilt = [reprice(x) for x in history]
                        for x, y in zip(history,rebuilt):
                            r.need((x['closed'],x['net'],x['kind']) == (y['closed'],y['net'],y['kind']))
                        curr = reprice(e)
                        r.need(curr['net'] is not None)
                        audit['new_returns'] += curr['net'] != e['net']
                        # Deliberately supply current and future outcomes as contaminants too.
                        future = dict(curr,decision=t+r.HOUR,closed=t+2*r.HOUR)
                        gate = r.decide([future, curr] + list(reversed(rebuilt)),curr)
                        audit['changed'] += gate != actual_gate
                        audit['trials'] += 1
                        r.need(gate == actual_gate)
                        # Positive control: erroneously mix current outcome into an allegedly prior window.
                        bad = rebuilt[-4:] + [curr]
                        leaked.append(len(bad)==5 and all(x['net'] is not None for x in bad)
                                      and sum(x['net'] for x in bad) < 0)
                    audit['broken_disagrees'] += leaked[0] != leaked[1]
                    audit['opportunities'] += 1
                    if e['net'] is not None:
                        cash += e['net']
                    prior.append(e)
                results[key] = dict(audit)
    totals = {k:sum(v.get(k,0) for v in results.values()) for k in
              ('opportunities','trials','new_returns','changed','broken_disagrees')}
    r.need(totals['changed']==0 and totals['broken_disagrees']>0 and totals['new_returns']>=totals['opportunities'])
    print(totals)
    r.save('Perturbation.json',dict(source=score.COVERAGE,method=r.h(Path(__file__)),totals=totals,paths=results))

if __name__ == '__main__':
    experiment()
