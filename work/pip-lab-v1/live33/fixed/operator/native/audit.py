"""Check original and staged files, test records, synthetic gate and selected contributions."""
import json,hashlib,sys,runpy
from pathlib import Path
HERE=Path(__file__).resolve().parent
OP=HERE.parent
FIX=OP.parent
TEAMS=["evidence50/native","execution/eight","costs/eight/public","robustness/eight","ideas/eight/native","routing/actual","opportunity/upstream","validation/eight","dataset/eight","visual/native","challenge/native"]
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def need(ok):
    if not ok:raise ValueError("failed native audit")
def changes():
    a,b=(OP/'trial03.json'),(OP/'trial04.json')
    checks=read(HERE/'Checks.json')
    need(h(a)==checks['baseline']=='0cd31789e02ca0b91632ead1fa7fa9c918ba423d8d8a282d56f06716bb5f11c6' and h(b)==checks['staged']=='7a44529f316da0eff425c6e18678a4247f873781fe2b56b9747586b1655cef7e')
    for name,n in [('targeted',17),('complete',2258)]:
        t=checks[name]
        need(t['tests']==n and t['elapsed']>0 and not any(t[k] for k in ('errors','failed','denied','expected_failures','skipped')))
    old,new=read(a),read(b)
    need(len(new)==349 and new.keys()-old.keys()=={'tests/test_reference_wake.py'} and
         set(k for k in old if new.get(k)!=old[k])=={'data/entry_quotes.py'})
    for index,table in ((a,old),(b,new)):
        source=index.with_suffix('')
        need(all((source/f).resolve().is_relative_to(source) and h(source/f)==v for f,v in table.items()))
    focus='data/entry_quotes.py'
    prior=(OP/'trial03'/focus).read_text(encoding='utf8')
    for original,changed in [["        # A timer may wake early. Wait once for any remaining gap and verify\n        # the actual boundary at dispatch instead of relying on sleep alone.\n        if reference_guard is not None:\n            remaining = pace.due - time.monotonic()\n            if remaining > 0:\n                await asyncio.sleep(remaining)","        # A timer can wake early twice. A single extra clock tick is allowed\n        # only if the second wait made progress. Keep the original deadlines,\n        # proof checks and final no-early-send test. This never retries a read.\n        if reference_guard is not None:\n            first = time.monotonic()\n            remaining = pace.due - first\n            if remaining > 0:\n                if pace.due >= deadline:\n                    raise TimeoutError\n                await asyncio.sleep(remaining)\n                second = time.monotonic()\n                if first < second < pace.due:\n                    tick = min(.016, time.get_clock_info(\"monotonic\").resolution)\n                    padding = min(tick, (deadline - pace.due) / 2)\n                    await asyncio.sleep(pace.due - second + padding)"],["            if sent < pace.due:\n                raise Unavailable(\"reference pacing incomplete\")","            if sent < _COOL.get(client, {}).get(\"api.jup.ag\", 0):\n                raise Unavailable(\"on cooldown\")\n            if sent < pace.due:\n                raise Unavailable(\"reference pacing incomplete\")"]]:
        need(prior.count(original)==1)
        prior=prior.replace(original,changed)
    need((OP/'trial04'/focus).read_text(encoding='utf8')==prior)
    need(h(HERE/'Timers.json')=='2a9c61fc955e54a1b1c18129f90790f92fe387643eae98a7df6576a32fbf319e')
    need(h(HERE/'Outcome.json')=='293dfd2ca8912abfff67e25c0472eeed031f1a01f4df56d0519fd87488c1f40d')
    need(h(FIX/'evidence50/joined/Verification.json')=='7da3a08d81db397b6ba9da64ee86a2276d71deeb1dce5c7a690421769ff5815e')
    need(h(FIX/'challenge/wake/Receipt.json')=='547f52328da574683c30bff692169cf2202a588eb32bcaa9b3cb50d6624c9418')
def selected():
    third=read(OP/'study/Contributions.json')
    prior=read(OP/'Roster.json')['records']+third['closed']
    for r in prior:need(h(FIX/r['file'])==r['sha256'])
    ids={r.get('agent',r.get('owner')) for r in prior}
    items=[]
    for team in TEAMS:
        lead=team.split('/')[0]
        folder=FIX/team
        members=read(folder/'Owners.json')
        need(len(members)==3)
        for line in members:
            owner=line.get('id',line.get('owner'))
            identity='/root/'+lead+('' if owner==lead else '/'+owner)
            p=(folder/(line.get('file') or line['files'][0])).resolve()
            need(p.is_file() and p.stat().st_size>25 and p.is_relative_to(folder))
            items.append(dict(agent=identity,file=p.relative_to(FIX).as_posix(),task=line['task'],sha256=h(p)))
    need(len(ids)==33 and {r['agent']for r in items}==ids)
    need(len({x['task'] for x in items})==33 and len({x['file']for x in prior+items})==132)
    need(len({x['sha256'] for x in items})==33 and not {x['sha256']for x in items}.intersection(x['sha256']for x in prior))
    return dict(teams=11,agents=33,deliveries=132,prior=h(OP/'study/Contributions.json'),records=items)
if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    changes()
    raw=(json.dumps(selected(),sort_keys=True,indent=2)+'\n').encode('ascii')
    dest=HERE/'Team.json'
    if sys.argv[1:]==['seal']:
        with dest.open('xb') as fp:fp.write(raw)
    need(dest.read_bytes()==raw)
    print('PASS 33 owners, 132 selected deliverables, one module change and one test file, 2258 tests logged',h(dest))
