"""Post-replay accounting diagnostic. Reads only the sealed independent result. No policy selection."""
from pathlib import Path
import hashlib
import json
from datetime import datetime, UTC
from math import floor
import sys

HERE = Path(__file__).resolve().parent
PIN = '141846c9b6d84d65bb51799fd1e33eacab8b1d591b6012b67373132028a5108a'


def check(value):
    if not value:
        raise ValueError('accounting mismatch')


def gross(t):
    return floor(t[5] * t[6]) - t[5]


def iso(t):
    return datetime.fromtimestamp(t,UTC).isoformat(timespec='hours')


def diagnostic(baseline, persist):
    original = baseline['trades']
    retained = persist['trades']
    old = {r[0]:i for i,r in enumerate(original)}
    new = {r[0]:i for i,r in enumerate(retained)}
    check(len(new) == len(retained) and len(old) == len(original))
    shared = old.keys() & new.keys()
    check(all(original[old[t]][1] == retained[new[t]][1] for t in shared))
    old_only = old.keys() - new.keys()
    new_only = new.keys() - old.keys()
    # A decision missing from the second book is classified by its state at that very decision.
    placement = {'previously_extended_same': [], 'previously_extended_other': [], 'other_busy': [], 'free': []}
    for t in sorted(old_only):
        before = original[old[t]]
        held = next((r for r in retained if r[2] <= t <= r[3]), None)
        if held is None:
            label = 'free'
        elif t >= held[2] + 24 * 3600:
            label = 'previously_extended_' + ('same' if held[1] == before[1] else 'other')
        else:
            label = 'other_busy'
        placement[label].append(t)
    check(sum(map(len,placement.values())) == len(old_only))
    # A narrow accounting subset requires a common purchase, a single consecutive
    # repurchase of that same asset and exactly the same outer sale time.
    matched, used = [], set()
    for t in sorted(shared):
        i = old[t]
        hold = retained[new[t]]
        if i + 1 == len(original):
            continue
        a, b = original[i:i+2]
        if not (a[1] == b[1] and hold[3] == b[3] and b[0] in old_only):
            continue
        check(a[0] not in used and b[0] not in used)
        used.update((a[0],b[0]))
        change = hold[7] - a[7] - b[7]
        raw = gross(hold) - gross(a) - gross(b)
        hours = (b[2]-a[3]) // 3600
        check(hours >= 6)
        matched.append({'symbol':hold[1], 'first_entry':iso(a[2]), 'first_sale':iso(a[3]),
                        'repurchase':iso(b[2]), 'final_sale':iso(b[3]), 'baseline_gap_hours':hours,
                        'principal':[a[5],b[5],hold[5]], 'reasons':[a[4],b[4],hold[4]],
                        'net':[a[7],b[7],hold[7]], 'net_change':change, 'gross_change':raw,
                        'charges_saved':change - raw})
    restored_net = sum(z['net_change'] for z in matched)
    rest = sum(r[7] for r in retained if r[0] not in used) - sum(r[7] for r in original if r[0] not in used)
    delta = persist['net'] - baseline['net']
    check(delta == restored_net + rest)
    exposure = lambda v: sum((r[3]-r[2])//3600 + (r[4]=='stop') for r in v)
    counts = {k:len(v) for k,v in placement.items()}
    return {'original_only':len(old_only), 'revised_only':len(new_only), 'shared':len(shared),
            'original_only_by_state':counts, 'outer_time_matches':matched,
            'matched_count':len(matched), 'matched_net_change':restored_net,
            'matched_gross_change':sum(z['gross_change'] for z in matched),
            'matched_charges_saved':sum(z['charges_saved'] for z in matched),
            'other_net_change':rest, 'net_change':delta,
            'hours':[exposure(original), exposure(retained)],
            'additional_principal_hours':persist['principal_hours'] - baseline['principal_hours']}


def main():
    check(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode)
    data = (HERE/'Replica.json').read_bytes()
    check(hashlib.sha256(data).hexdigest()==PIN)
    books = json.loads(data)
    paths = sorted({key.rsplit('/',1)[0] for key in books})
    check(len(paths)==15)
    result = {'replica':PIN, 'scope':'Retrospective accounting subsets only. No new rule or signal.',
              'comparisons':{k:diagnostic(books[k+'/baseline'],books[k+'/persist']) for k in paths}}
    output = (json.dumps(result, indent=2, sort_keys=True, allow_nan=False)+'\n').encode()
    p = HERE/'Displacement.json'
    check(p == p.resolve() and not p.is_symlink())
    if not p.exists():
        with p.open('xb') as f:
            f.write(output)
    check(p.read_bytes()==output)
    print(hashlib.sha256(output).hexdigest())
    for k,v in result['comparisons'].items():
        print(k, v['matched_count'], v['matched_net_change'], v['other_net_change'], v['additional_principal_hours'])


if __name__ == '__main__':
    main()
