"""One fixed read of the rotating public scanner records. Exports counts only."""
from pathlib import Path
from collections import Counter
from datetime import datetime, timedelta, timezone
import sys, json, hashlib
D = Path(__file__).resolve().parent
APP = D.parents[3]/"outputs"/"crypto_consensus"
SRC = APP/"runtime"/"mainnet"
IL = timezone(timedelta(hours=2))
def iso(t):
    return datetime.fromtimestamp(t,IL).isoformat(timespec="seconds")
def count():
    start = datetime(2026,12,29,5,tzinfo=IL).timestamp()
    stop = datetime(2026,12,29,18,40,53,tzinfo=IL).timestamp()
    rows = []
    for f in sorted(SRC.glob('decisions*.jsonl')):
        assert f.resolve().parent == SRC and not f.is_symlink()
        for line in f.read_bytes().splitlines(keepends=True):
            if not line.endswith(b'\n'):
                raise ValueError('Incomplete log line. Do not change the source.')
            record = json.loads(line)
            if start <= record['at'] < stop:
                rows.append(record)
    rows.sort(key=lambda r:r['at'])
    if not rows or rows[0]["at"]>start+60 or rows[-1]["at"]<stop-60:
        raise ValueError('The fixed history is no longer available. Preserve the signed-off aggregate.')
    assert max(b['at']-a['at'] for a,b in zip(rows,rows[1:])) < 60
    roles={v['agent'] for v in rows[0]['votes']}
    assert len(roles)==12
    obs = Counter()
    paired = Counter()
    tallies = Counter()
    top = max(r['yes'] for r in rows)
    best = []
    for r in rows:
        v = {v['agent']:v for v in r['votes']}
        assert set(v)==roles and len(r['votes'])==12
        assert sum(t['vote']=='YES' for t in v.values())==r['yes']
        assert all(t['vote'] in ('YES','NO') for t in v.values())
        assert r['reference_only'] is True and r['roster']=='flip12-v1'
        assert all(v[k]['vote']=='NO' for k in ['POSITION_SIZER','SNIPER_EXEC','EXIT_MANAGER'])
        for flag in ['approved','entered','faults']:
            obs[flag]+=int(bool(r[flag]))
        for key in ['MACRO_CHIEF','RUG_GUARD']:
            obs[key]+=int(key in r['vetoes'])
        reason=v['MACRO_CHIEF']['reason']
        if r['quote_status']=='Two-way quote checked':
            category = ('impact' if reason.startswith("Impact ") else
                        'round_trip' if reason.startswith("Entry and immediate exit could cost over 5%") else 'other')
            paired[category]+=1
        if r['sniper_trigger']=='Entry trigger met':
            obs['chart']+=1
        if r['yes']==top:
            best.append(dict(time=iso(r['at']),support=top,
                cost_percent=round(float(v['EXIT_MANAGER']['reason'].split('%')[0].split()[-1]),3)))
        tallies.update(k for k in v if v[k]['vote']=='YES')
    return dict(day='2026-12-29',start=iso(start),end_exclusive=iso(stop),
        first=iso(rows[0]['at']),last=iso(rows[-1]['at']),reviews=len(rows),
        ballots=12*len(rows),assets=len({r['mint'] for r in rows}),cycles=len({r['cycle'] for r in rows}),
        watch_only=len(rows),lineup='flip12-v1',yes_histogram=dict(Counter(r['yes'] for r in rows)),
        top=best,checks=dict(obs),checked_both_sides=sum(paired.values()),quote_blocks=dict(paired),
        yes_per_role={k:tallies[k] for k in sorted(roles)},
        source_versions={file:hashlib.sha256((APP/file).read_bytes()).hexdigest()
                         for file in ['agents/trade.py','core/pipeline.py','agents/risk.py']})
if __name__=='__main__':
    assert sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
    b=(json.dumps(count(),indent=2,sort_keys=True)+'\n').encode()
    p=D/'ReviewCounts.json'
    if sys.argv[1:]==['--record']:
        with p.open('xb') as out: out.write(b)
    assert p.read_bytes()==b
    print(b.decode())
