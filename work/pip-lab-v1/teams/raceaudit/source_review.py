"""Offline public-source check. Reads only the saved study and its public data."""
from pathlib import Path
from datetime import datetime, UTC
from decimal import Decimal
import io, csv, hashlib, json, struct, zipfile

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
RAW = LAB.parent / 'pip-eight-evidence'
ARCH = LAB.parent / 'pip-leap' / 'architecture'
DECLARED = {
    'majors': ('BNBUSDT BTCUSDT ETHUSDT SOLUSDT TAOUSDT XRPUSDT ZECUSDT'.split(), '2024-07', '2026-08'),
    'solana': ('BONKUSDC JUPUSDC ORCAUSDC PYTHUSDC RAYUSDC SOLUSDC WIFUSDC'.split(), '2024-12', '2026-12')
}
def utc(month):
    return int(datetime.fromisoformat(month + '-01T00:00:00+00:00').timestamp())
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def js(path):
    return json.loads(path.read_bytes())
def verify(path, expected):
    assert sha(path) == expected, path.name
def public_rows(path, expected, time0, n, step, side_hash=None):
    verify(path,expected)
    side = path.with_suffix('.zip.CHECKSUM')
    if side_hash:
        verify(side,side_hash)
    assert side.read_text(encoding='ascii').split() == [expected,path.name]
    unit = 1000 if time0 < utc('2025-01') else 1000000
    with zipfile.ZipFile(path) as z:
        assert z.namelist() == [path.with_suffix('.csv').name]
        rows = z.read(z.namelist()[0]).splitlines()
        assert len(rows) == n
        for i, line in enumerate(rows):
            x = line.split(b',')
            start = time0 + i*step
            assert len(x)==12 and int(x[0]) == start*unit and int(x[6]) == (start+step)*unit-1
            yield x
def broad(symbols, data):
    manifest = ARCH / 'manifest.json'
    verify(manifest,data['source'])
    index = js(manifest)['sources']
    total = {}
    for item in index:
        sym = item['symbol']
        assert sym in symbols
        f = sym+'-1h-'+item['month']+'.zip'
        assert f == item['file']
        path = ((RAW/'macro-archive') if sym=='BTCUSDT' else ARCH/'archive') / f
        start = utc(item['month'])
        for i,x in enumerate(public_rows(path,item['sha256'],start,item['bars'],3600)):
            key = (sym, start + i*3600)
            assert key not in total and int(x[8]) > 0
            total[key] = tuple(float(x[k]) for k in (1,2,3,4,7,8,10))
    assert len(index)==175
    return total,len(index),len(total)
def ecosystem(symbols, data):
    folder = LAB/'teams/tape/output'
    sums = folder/'SHA256SUMS'
    verify(sums,data['source'])
    for line in sums.read_text().splitlines():
        checksum, fn = line.split()
        assert Path(fn).name==fn
        verify(folder/fn,checksum)
    total = {}
    zips = rows = 0
    for item in csv.DictReader((folder/'sources.csv').read_text().splitlines()):
        fn = item['archive']
        sym = fn.split('-')[0]
        assert sym in symbols and Path(fn).name==fn
        n = int(item['rows'])
        start = int(datetime.fromisoformat(item['first_open']).timestamp())
        assert start >= int(datetime.fromisoformat(item['start']).timestamp())
        assert start+300*n == int(datetime.fromisoformat(item['end_exclusive']).timestamp())
        stream = public_rows(RAW/'candles'/fn,item['sha256'],start,n,300,item['checksum_sha256'])
        assert n%12==0 and start%3600==0
        zips += 1
        rows += n
        for i in range(n // 12):
            block = [next(stream) for _ in range(12)]
            t = start + i*3600
            if not data['start'] <= t < data['end']:
                continue
            trades = [r for r in block if int(r[8])>0]
            if not trades:
                continue
            key = (sym,t)
            assert key not in total
            q = lambda k: float(sum(Decimal(r[k].decode('ascii')) for r in trades))
            total[key] = (float(trades[0][1]), max(float(r[2]) for r in trades),
                          min(float(r[3]) for r in trades), float(trades[-1][4]),
                          q(7),sum(int(r[8]) for r in trades),q(10))
    assert zips == 198
    return total,zips,rows
def check_mood():
    folder = LAB/'teams/mood'
    metadata = js(folder/'source.json')
    raw = folder/'alternative-me-fng.json'
    verify(raw,metadata['raw_sha256'])
    verify(folder/'daily.csv',metadata['csv_sha256'])
    table = {}
    for row in js(raw)['data']:
        t = int(row['timestamp'])
        if utc('2024-07') <= t < utc('2026-12'):
            assert t % 86400 == 0 and t not in table
            table[t] = int(row['value'])
    missing = [datetime.fromtimestamp(t,UTC).date().isoformat()
               for t in range(utc('2024-07'),utc('2026-12'),86400) if t not in table]
    assert missing==['2024-10-26']
    csv_table = [(int(r['t']),int(r['value'])) for r in csv.DictReader((folder/'daily.csv').read_text().splitlines())]
    assert csv_table == sorted(table.items())
    return {'days':len(table),'missing_dates':missing,'raw_hash':sha(raw),'point_in_time_proven':False}
def main():
    report = {'scope':'SHA-256 of local checksums and archives, hourly reconstruction and comparison with binary inputs. No remote authenticity or publication-time check.', 'mood':check_mood()}
    for name, (syms, start, end) in DECLARED.items():
        meta = js(LAB/'inputs'/(name+'.json'))
        assert meta['start']==utc(start) and meta['end']==utc(end) and meta['symbols']==syms
        assert meta['group']==name and meta['hours']==(utc(end)-utc(start))//3600
        field = LAB/'inputs'/(name+'.bin')
        verify(field,meta['sha'])
        assert field.stat().st_size==meta['hours']*7*56
        rebuilt,archives,count = (broad if name=='majors' else ecosystem)(syms,meta)
        hourly = struct.iter_unpack('<7d',field.read_bytes())
        valid = len(rebuilt)
        missing = {}
        for sym in syms:
            excluded=0
            for t in range(utc(start),utc(end),3600):
                raw = rebuilt.pop((sym,t), None)
                excluded += raw is None
                assert next(hourly)==(raw or (0.,)*7), (sym,t)
            missing[sym]=excluded
        assert not rebuilt and next(hourly,None) is None
        report[name]={'verified_archives':archives,'input_record_count':count,'observed_symbol_hours':valid,
                      'absent_symbol_hours':sum(missing.values()), 'absent_by_pair':missing,
                      'manifest_sha256':meta['source'],'binary_sha256':sha(field)}
        print(name,report[name],flush=True)
    (HERE/'sources.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
if __name__=='__main__':
    main()
