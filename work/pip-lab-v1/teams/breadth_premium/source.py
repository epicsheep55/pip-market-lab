"""PIP-249 public, local, read-only archive reader. No price series leave memory."""
from calendar import monthrange
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass, field
from datetime import date, timedelta
import hashlib
import io
import json
from pathlib import Path
import re
import zipfile

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parents[1]
WORK = LAB.parent
EPOCH = date(1970, 1, 1)
S = 100_000_000
NAMES = 'ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP'.split()
EXTRA = 'AVAX DOT ICP MATIC SOL TON JUP PYTH RAY TAO ZEC BONK ORCA WIF'.split()
FIELDS = ('SOL','TAO','ZEC')
PINS = {
    'three_places/Source.json':'ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8',
    'sectors/Downloads.json':'ae0b5ff30fcfe112a017f9969e35d0f13534c08ee339039589bde4b0ec64ca62',
    'solana_history/Downloads.json':'270afb2371e2a86b4f96531d1a1f44e1e66a97e80b2fc30ae727782fca6333cf',
    'later_archive/Manifest.json':'d3bf659e2ffd8cfc24c7777da16c094f2b2f361e4b2ae84b907abe9a39130ed6',
    'field/0.json':'6f249f807869b73bad6faa7d3391cea53ca38e50470c1c18941a84871b7c1a20',
    'field/1.json':'01f253da67144151953c95624bd6b0525d0717d4afa76c32374ae81fdae8347f',
}
TODAY = date(2024, 1, 1)
END = date(2026, 11, 30)
ONE = timedelta(days=1)
DP = re.compile(r'[0-9]+(?:[.][0-9]{1,8})?')


def require(ok, why):
    if not ok:
        raise ValueError(why)


def digest(b):
    return hashlib.sha256(b).hexdigest()


def read(path, pin=None, limit=4_000_000):
    require(path.resolve() == path and path.is_relative_to(WORK)
            and path.is_file() and 0 < path.stat().st_size <= limit, path.name)
    b = path.read_bytes()
    if pin:
        require(digest(b) == pin, 'hash ' + path.name)
    return b


def fixed(s):
    require(DP.fullmatch(s), 'decimal')
    p, _, q = s.partition('.')
    return int(p)*S + int(q.ljust(8,'0'))


@dataclass
class Tape:
    opening: dict = field(default_factory=dict)
    close: dict = field(default_factory=dict)
    turnover: dict = field(default_factory=dict)
    counts: Counter = field(default_factory=Counter)


def rows(b):
    return csv.reader(io.StringIO(b.decode('ascii'), newline=''), strict=True)


def daily(manifest):
    prefix = LAB/'three_places'
    files = {key:read(prefix/key, pin) for key,pin in manifest['sources'].items()}
    require(manifest['calendar_days'] == 2587 and manifest['price_rows'] == 31044,
            'daily history shape')
    out = {}
    for n in NAMES:
        a = rows(files['prices/'+n+'.csv'])
        b = rows(files['support/'+n+'.csv'])
        require(next(a) == ['date','open','high','low','close']
                and next(b) == ['open_ms','volume','close_ms','trades'], 'daily headers')
        tape = out[n] = Tape()
        for i, (quote, vol) in enumerate(zip(a,b,strict=True)):
            d = date(2019,11,1)+i*ONE
            ms = (d-EPOCH).days*86_400_000
            o,h,l,c,v = map(fixed, [*quote[1:], vol[1]])
            require(quote[0] == d.isoformat() and int(vol[0]) == ms
                    and int(vol[2]) == ms+86_399_999 and int(vol[3])>0
                    and 0 < l <= min(o,c) <= max(o,c) <= h and v > 0, 'daily '+n)
            if d >= TODAY:
                tape.opening[d],tape.close[d],tape.turnover[d] = o,c,l*v
                tape.counts['active'] += 1
        require(i == 2586 and d == END, 'daily range')
    return out


def attach_day(tape, day, block, nslots):
    # No inference from the availability of later bars at an opening.
    if 0 in block:
        tape.opening[day] = block[0][0]
    if nslots-1 in block:
        tape.close[day] = block[nslots-1][1]
    if len(block) == nslots:
        tape.turnover[day] = min(r[2] for r in block.values()) * sum(r[3] for r in block.values())


def consume(tape, path, year, month, step, pins):
    archive = read(path, pins.get('sha256'))
    proof = read(Path(str(path)+'.CHECKSUM'), pins.get('proof_sha256'), 300)
    require(proof.decode('ascii').split() == [digest(archive),path.name], 'checksum '+path.name)
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        info, = z.infolist()
        require(info.filename == info.orig_filename == path.stem+'.csv'
                and 0 < info.file_size <= 3_000_000 and not info.flag_bits & 1, path.name)
        raw = z.read(info)
    if 'member_sha256' in pins:
        require(digest(raw) == pins['member_sha256'], 'unpacked hash')
    unit = 1_000 if year == 2024 else 1_000_000
    start = date(year,month,1)
    count = monthrange(year,month)[1]
    t0 = (start-EPOCH).days*86_400
    nslots = 86_400//step
    last,seen,short = -1,0,0
    blocks = defaultdict(dict)
    for r in rows(raw):
        require(len(r) == 12 and r[0].isdigit() and r[6].isdigit() and r[8].isdigit(), 'bar shape')
        offset, remainder = divmod(int(r[0])-unit*t0, step*unit)
        require(not remainder and last < offset < count*nslots, 'bar UTC')
        last = offset
        seen += 1
        if int(r[6]) != int(r[0])+step*unit-1:
            require(int(r[0]) <= int(r[6]) < int(r[0])+step*unit-1, 'invalid close')
            # Reject incomplete intervals already flagged in the pinned source.
            short += 1
            tape.counts['truncated'] += 1
            continue
        o,h,l,c,v,q = map(fixed,[*r[1:6],r[7]])
        require(0 < l <= min(o,c) <= max(o,c) <= h, 'intraday prices')
        if not int(r[8]) or not v or not q:
            tape.counts['inactive'] += 1
            continue
        require(999*l*v <= 1000*q*S <= 1001*h*v, 'intraday turnover')
        d,j = divmod(offset,nslots)
        blocks[d][j] = (o,c,l,v)
        tape.counts['active'] += 1
    require(seen > 0, 'empty month')
    require(short == pins.get('discarded',{}).get('truncated',0), 'truncation count')
    tape.counts['absent_intervals_in_files'] += count*nslots-seen
    tape.counts['files'] += 1
    for d,block in blocks.items():
        attach_day(tape, start+d*ONE, block, nslots)
    return digest(archive),digest(proof)


def read_all():
    docs = {name:json.loads(read(LAB/name,pin)) for name,pin in PINS.items()}
    base = docs['three_places/Source.json']
    check_min = {n:fixed(base['minimum'][n+'USDT'])//S for n in NAMES}
    require(check_min == {n:(1 if n=='DOGE' else 5) for n in NAMES}, 'minimum')
    for key in ['field/0.json','field/1.json']:
        require(all(fixed(docs[key]['min'][n+'USDT']) == 5*S for n in FIELDS), 'extra minimum')
    tapes = daily(base)
    guides = {(r['symbol'][:-4],r['month']):r for key in
              ('sectors/Downloads.json','solana_history/Downloads.json') for r in docs[key]['files']}
    later = {r['file']:r for r in docs['later_archive/Manifest.json']['sources']}
    classic = WORK/'pip-leap/architecture/archive'
    hashes = {}
    for name in EXTRA:
        t = tapes[name] = Tape()
        for k in range(35):
            year,month = 2024+k//12,1+k%12
            label = f'{year}-{month:02}'
            step = 3600
            pins = {}
            if name in ('BONK','ORCA','WIF'):
                if year < 2025:
                    t.counts['outside_months'] += 1
                    continue
                folder = WORK/'pip-eight-evidence/sibling-archive'
                step = 300
            elif name in ('TAO','ZEC'):
                if label < '2024-07':
                    t.counts['outside_months'] += 1
                    continue
                folder = classic if label < '2026-08' else LAB/'later_archive'
                if label >= '2026-08':
                    rec = later[f'{name}USDT-1h-{label}.zip']
                    pins = dict(sha256=rec['sha256'],proof_sha256=rec['checksum_sha256'])
            else:
                secondary = name in ('JUP','PYTH','RAY')
                if secondary and label < '2024-03':
                    t.counts['outside_months'] += 1
                    continue
                g = guides[name,label]
                if g['status']=='missing':
                    require(name in ('MATIC','TON') and g['http']==404, 'provider missing')
                    t.counts['missing_months'] += 1
                    continue
                require(g['status']=='verified' and g['folder'] in ('new','classic'), 'archive guide')
                pins = g['info']
                folder = LAB/('solana_history' if secondary else 'sectors')/'archive'
                if g['folder']=='classic':
                    folder = classic
            freq = '1h' if step==3600 else '5m'
            path = folder/f'{name}USDT-{freq}-{label}.zip'
            hashes[path.name] = consume(t,path,year,month,step,pins)
    require(len(tapes)==26, 'universe')
    meta = {'pins':PINS, 'monthly_files':len(hashes),
            'monthly_archive_and_proof_pin':digest(json.dumps(hashes,sort_keys=True).encode('ascii')),
            'symbols':{}}
    for n,t in sorted(tapes.items()):
        require(t.turnover and t.turnover.keys() <= t.opening.keys() & t.close.keys(),'completeness')
        meta['symbols'][n] = dict(interval='1d' if n in NAMES else '5m' if n in ('BONK','ORCA','WIF') else '1h',
                                  complete_days=len(t.turnover), incomplete_or_absent=(END-TODAY).days+1-len(t.turnover),
                                  first=str(min(t.turnover)), last=str(max(t.turnover)),
                                  opens=len(t.opening),closes=len(t.close),
                                  reference_min_usd=check_min.get(n,5 if n in FIELDS else None), **t.counts)
    return tapes,meta
