"""Rolling archive import with a temporary on-disk index. No exchange access."""
from bisect import bisect_left
from datetime import datetime, timezone
import json
import mmap
import struct
import sys
import tempfile

import trend as t
import earlier
import spot

n, S, CH = t.n, t.S, t.CH
HISTORY = t.HERE / 'historical-freeze.json'
BASE, END = n.stamp('2020-12-01'), n.stamp('2025-01-01')
LOOKBACK = t.LONG * CH + S
RECORD = struct.Struct('<5d')


def plan():
    files = [t.HERE / f for f in ('Historical-plan.md', 'history.py', 'freeze.json')]
    files += [t.PARENT / f for f in ('earlier.py', 'older.py', 'historical-index.json')]
    return {p.relative_to(t.PARENT).as_posix(): n.sha(p.read_bytes()) for p in files}


class Tape:
    def __init__(self, data):
        self.data = data
        self.gaps = []
        self.meta = {}

    def __contains__(self, stamp):
        if not BASE <= stamp < END or stamp % S:
            return False
        return struct.unpack_from('<d', self.data, (stamp - BASE) // S * RECORD.size)[0] > 0

    def __getitem__(self, stamp):
        if stamp not in self:
            raise t.Incomplete('missing required bar at ' + n.iso(stamp))
        return RECORD.unpack_from(self.data, (stamp - BASE) // S * RECORD.size)

    def load(self):
        idx = n.read('historical-index.json')
        for month in spot.months('2020-12', '2024-12'):
            bars, details = earlier.one(month)
            n.ok(details == idx[month], 'index mismatch ' + month)
            self.meta[month] = details['check']
            for stamp, row in bars.items():
                RECORD.pack_into(self.data, (stamp - BASE) // S * RECORD.size, *row)
                n.ok(stamp in self, 'record index mismatch')
            del bars
        self.gaps = [ts for ts in range(BASE, END, S) if ts not in self]


def available_calendar(q, lo, hi):
    """Identical channel conditions, decisions only after full prior observations."""
    entries, exits = [], set()
    skipped = 0
    for stamp in range(lo, hi, CH):
        i = bisect_left(q.gaps, stamp)
        if i and q.gaps[i - 1] >= stamp - LOOKBACK:
            skipped += 1
            continue
        prev = [q[stamp - j * CH - S][3] for j in range(1, t.LONG + 1)]
        close, turnover = q[stamp - S][3:]
        if close > max(prev) and turnover >= 500:
            entries.append(stamp)
        if close < min(prev[:t.SHORT]):
            exits.add(stamp + S)
    return (entries, exits), skipped


def blocked(message):
    return dict(status=message, n=None, wins=None, net=None, stress=None, no_best=None)


def run_case(q, lo, hi, cal):
    try:
        primary = t.replay(q, lo, hi, cal, n.CASES['primary'])
        stress = t.replay(q, lo, hi, cal, n.CASES['stress'])
    except t.Incomplete as exc:
        return blocked('unresolved, ' + str(exc))
    result = {key: primary[key] for key in ('n', 'wins', 'net', 'no_best')}
    result.update(status='priced', stress=stress['net'], primary=primary, stressed=stress,
                  interval=n.ci(primary['trades'], lo, hi))
    return result


def period(q, lo, hi):
    gaps = [x for x in q.gaps if lo - LOOKBACK <= x < hi]
    cal, skipped = available_calendar(q, lo, hi)
    info = dict(start_utc=n.iso(lo), end_exclusive_utc=n.iso(hi), absent=len(gaps),
                absent_warmup=sum(x < lo for x in gaps), omitted_decisions=skipped,
                first_missing_utc=n.iso(gaps[0]) if gaps else None)
    try:
        exact = t.signals(q, lo, hi)
    except t.Incomplete as exc:
        n.ok(bool(gaps), 'unaccounted gap')
        strict = blocked('incomplete, ' + str(exc))
        info['gap_sensitivity'] = run_case(q, lo, hi, cal)
    else:
        n.ok(not gaps and not skipped and exact == cal, 'calendar mismatch')
        strict = run_case(q, lo, hi, exact)
    info.update(strict)
    return info


def main():
    n.ok(t.source_hashes() == json.loads(t.FREEZE.read_bytes())['hashes'], 'strategy changed')
    if sys.argv[1:] == ['--freeze']:
        n.ok(not HISTORY.exists(), 'already frozen')
        t.save(HISTORY.name, dict(frozen_utc=datetime.now(timezone.utc).isoformat(), hashes=plan()))
        return
    n.ok(sys.argv[1:] == [] and plan() == json.loads(HISTORY.read_bytes())['hashes'], 'plan changed')
    windows = [(str(y), y, y + 1) for y in range(2021, 2025)] + [('continuous', 2021, 2025)]
    result = dict(name='Slow SOL channel', strategies_tested=1, proxy='SOLUSDT, USDT at USD 1',
                  assumptions='Frozen rule and fees. Single USD 8 start per period, no deposits.',
                  limitations='Overlapping periods and hypothetical present costs. Strict results require all bars. Gap sensitivity rebuilds lookback while flat and cannot bridge an unpriced trade.',
                  periods={})
    with tempfile.TemporaryFile(dir=t.HERE) as file:
        file.truncate((END - BASE) // S * RECORD.size)
        with mmap.mmap(file.fileno(), 0) as data:
            q = Tape(data)
            q.load()
            result['archive_sha256'] = q.meta
            result['missing_utc'] = [n.iso(x) for x in q.gaps]
            for label, start, stop in windows:
                row = period(q, n.stamp(f'{start}-01-01'), n.stamp(f'{stop}-01-01'))
                result['periods'][label] = row
                print(label, row['absent'], row['status'], flush=True)
                available = row.get('gap_sensitivity', row)
                print({k: available[k] for k in ('status', 'n', 'wins', 'net', 'stress', 'no_best')}, flush=True)
    t.save('historical.json', result)


if __name__ == '__main__':
    main()
