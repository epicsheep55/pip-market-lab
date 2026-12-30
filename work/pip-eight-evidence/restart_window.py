"""Describe the observed 00:51 scanner interruption using public event categories only."""
from __future__ import annotations

import json
import math

import native as n
from native import ok

START = n.stamp('2026-12-26T00:51')
END = START + 5*60
FILES = ('worker_errors', 'voter_events', 'progress', 'execution')


def summarize(events):
    failures = events['worker_errors']
    ok(len(failures) == 1, 'ambiguous scanner event')
    incident = failures[0]
    ok(incident.get('io') == [dict(errno=22, winerror=1450)] and incident['error']=='ExceptionGroup'
       and incident['causes']==['OSError'], 'unexpected failure fields')
    t = incident['at']
    ok(START <= t < START+60, 'wrong incident')
    progress = events['progress']
    prior = [p for p in progress if p['at'] < t][-1]
    restart, = [p for p in progress if p['state']=='restarting' and p['at'] >= t]
    ok(prior['online']==prior['voted']==12 and prior['run_id']==incident['run_id']
       and restart['restarts']==prior['restarts']+1, 'previous scanner')
    recovery = next(p for p in progress if p['at']>restart['at'] and p['online']==p['voted']==12)
    ok(recovery['run_id']!=prior['run_id'] and recovery['cycle']==prior['cycle']+1 and
       recovery['guardian_id']==prior['guardian_id'] and recovery['pid']==prior['pid'], 'recovery context')
    spawn = events['voter_events']
    ok(len(spawn)==len({r['agent'] for r in spawn})==12 and
       all(r['event']=='spawn' and r['run_id']==recovery['run_id'] for r in spawn), 'voter group')
    notices = [r for r in events['execution'] if r['at']>=t]
    ok([r['armed'] for r in notices]==[False,False,True] and
       all(r['pending'] is False for r in notices) and
       not any(r['message'].startswith(('Submitted.', 'Finalized swap recorded.')) for r in notices),
       'unexpected wallet interval')
    latest = max(r['at'] for r in spawn)
    ok(t<=notices[0]['at']<=restart['at']<=min(r['at'] for r in spawn)
       <= latest <= recovery['at'] < notices[-1]['at'] < END, 'time order')
    def elapsed(at):
        return round(at-t, 2)
    return dict(code=1450, started=n.iso(t), disarmed=elapsed(notices[0]['at']), spawned=elapsed(latest),
                voted=elapsed(recovery['at']), reconnected=elapsed(notices[-1]['at']), submitted=0)


def collect():
    state = n.ROOT.parents[1]/'outputs/crypto_consensus/runtime/mainnet'
    events = {}
    for name in FILES:
        path = state/(name+'.jsonl')
        ok(path.resolve()==path and path.stat().st_size<9_000_000, 'log location or size')
        parsed = (json.loads(row) for row in path.read_bytes().splitlines(keepends=True) if row.endswith(b'\n'))
        events[name] = [r for r in parsed if START<=r['at']<END]
    result = summarize(events)
    print(n.write('scanner-resume.json',dict(report=result,source=n.hashes(['restart_window.py']))),result)


def report():
    data = n.read('scanner-resume.json')
    ok(data['source']==n.hashes(['restart_window.py']), 'timeline changed')
    r = data['report']
    ok(r['code']==1450 and r['started']==n.iso(START) and r['submitted']==0
       and all(type(r[k]) is float and math.isfinite(r[k]) for k in ('disarmed','spawned','voted','reconnected'))
       and 0<=r['disarmed']<=r['spawned']<=r['voted']<r['reconnected']<END-START,'bad timeline')
    return r


if __name__=='__main__':
    collect()
