"""Bound public records for PIP-200. No network or service dependencies."""
import calendar
import csv
import hashlib
import io
import json
import math
import re
import struct
import sys
import zipfile
from datetime import datetime, UTC
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
WORK = LAB.parent
OLD = LAB/'teams/scale_question'
EXT = LAB/'later_archive'
H = 3600
BAR = struct.Struct('<7d')
NAMES = ('BNBUSDT','BTCUSDT','ETHUSDT','SOLUSDT','TAOUSDT','XRPUSDT','ZECUSDT')
MONTHS = {'validation':('2025-08','2025-09','2025-10','2025-11','2025-12','2026-01'),
          'extension':('2026-08','2026-09','2026-10','2026-11')}
ORIGINAL = 'a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
EARLIER = '761391255516741359daed3bdceb84a03d897089060fac157ae9127a4e9ec078'
LEGACY = {
    'teams/scale_question/Plan.md':'063e0a1390d1dd4242adf146a797ed4c2870ac2f67d6f78c707fcf9c5f40c47a',
    'teams/scale_question/Schema.md':'e15736cf8697df8019159d93460a36d09db066705a7c3b29caa99ed08ebe09b6',
    'teams/scale_question/Receipt.json':'d6e4f9b73dc679c9d219d1abbae5a21798ef2b0f8f03d0369e8891198359ff53',
    'teams/scale_question/Agreement.json':'e82b2befddf21712fd2199092c64e775e26b729e986a11ab69f5bdd7d1b59e21',
    'run01/receipt.json':'d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e',
    'run01/arm-11.json':'1829065ef9e2a4b2990f5471f7bb394b23e12bea351431a5e888d316a0712ac6',
    'protocol.json':ORIGINAL}


def check(ok, why='invariant'):
    if not ok:
        raise ValueError(why)


def ts(month):
    return int(datetime.fromisoformat(month+'-01').replace(tzinfo=UTC).timestamp())


def ym(t):
    return datetime.fromtimestamp(t,UTC).strftime('%Y-%m')


def month_size(month):
    y,m=map(int,month.split('-'))
    return calendar.monthrange(y,m)[1]*24


def endpoints(window):
    left,right=MONTHS[window][0],MONTHS[window][-1]
    return ts(left),ts(right)+H*month_size(right)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path,pin=None,limit=20_000_000):
    check(path==path.resolve() and path.is_relative_to(WORK) and path.is_file(), 'path '+path.name)
    check(0<path.stat().st_size<=limit, 'size '+path.name)
    data=path.read_bytes()
    check(pin is None or pin==sha(data), 'digest '+path.name)
    return data


def encode(data):
    return (json.dumps(data,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode('ascii')


def emit(file,value,verify=False):
    path=HERE/file
    check(path==path.resolve() and path.parent==HERE and not path.is_symlink(), 'output')
    data=encode(value)
    if not verify and not path.exists():
        with path.open('xb') as stream:
            stream.write(data)
    check(read(path)==data, 'different '+file)
    return sha(data)


def historical():
    manifest=json.loads(read(LAB/'protocol.json',ORIGINAL))['data']
    check(manifest['arms'][10]=='Adaptive mix' and manifest['hours'][10]==24)
    pins=LEGACY.copy()
    pins['Study.md']=manifest['spec']
    for script in ['tape.py','rules.py','sim.py','features.py']:
        pins['engine/'+script]=manifest['rules'][script]
    pins.update({'inputs/majors.'+ext:h for ext,h in manifest['sources']['majors'].items()})
    proof=json.loads(read(OLD/'Receipt.json',pins['teams/scale_question/Receipt.json']))
    for file in ('Accounts.json','Monthly.json','Original.json','Details.json','Controls.json','Sales.csv'):
        pins['teams/scale_question/'+file]=proof['sha256'][file]
    for file,h in pins.items():
        read(LAB/file,h)
    original=json.loads(read(LAB/'run01/receipt.json'))
    check(original['plan']==ORIGINAL and original['records'][10]['sha']==pins['run01/arm-11.json'])
    check(json.loads(read(OLD/'Agreement.json'))['differences_outside_tolerance']==0)
    return pins


def original_rules(pins):
    for module in ('rules.py','tape.py'):
        read(LAB/'engine'/module,pins['engine/'+module])
    sys.path.insert(0,str(LAB/'engine'))
    try:
        import rules,tape
    finally:
        sys.path.pop(0)
    for module in [rules,tape]:
        check(Path(module.__file__).resolve()==LAB/'engine'/(module.__name__+'.py'))
    return rules


def earlier_segment(pins,first,end):
    info=json.loads(read(LAB/'inputs/majors.json',pins['inputs/majors.json']))
    binary=read(LAB/'inputs/majors.bin',pins['inputs/majors.bin'])
    size=info['hours']
    check(info['sha']==sha(binary) and len(binary)==7*size*BAR.size and tuple(info['symbols'])==NAMES)
    check(info['start']<=first<end<=info['end'] and size*H==info['end']-info['start'])
    check(info['bar']=='open high low close quote count takerQuote' and first%H==end%H==0)
    a,b=((t-info['start'])//H for t in (first,end))
    return {s:list(BAR.iter_unpack(binary[(j*size+a)*BAR.size:(j*size+b)*BAR.size]))
            for j,s in enumerate(NAMES)}


def decode(archive,sidecar,name,month):
    stem=f'{name}-1h-{month}'
    check(sidecar.decode('ascii').split()==[sha(archive),stem+'.zip'], 'sidecar '+stem)
    with zipfile.ZipFile(io.BytesIO(archive)) as zipped:
        check(zipped.namelist()==[stem+'.csv'] and zipped.infolist()[0].file_size<=350_000,'member '+stem)
        raw=zipped.read(stem+'.csv').decode('ascii')
    rows=[]
    start=ts(month)
    for i,fields in enumerate(csv.reader(io.StringIO(raw))):
        check(len(fields)==12 and int(fields[0])==(start+i*H)*1_000_000, 'timestamp '+stem)
        o,hi,lo,c,volume,quote,buys,taker=map(float,[fields[k] for k in (1,2,3,4,5,7,9,10)])
        count=int(fields[8])
        check(all(math.isfinite(x) for x in (o,hi,lo,c,volume,quote,buys,taker)),'finite '+stem)
        check(0<lo<=min(o,c)<=max(o,c)<=hi and min(quote,volume,count)>0, 'inactive '+stem)
        check(0<=buys<=volume and 0<=taker<=quote and .999*lo*volume<=quote<=1.001*hi*volume, 'quantity '+stem)
        rows.append((o,hi,lo,c,quote,float(count),taker))
    check(len(rows)==month_size(month), 'count '+stem)
    return rows


def unpack(folder,record,old=False):
    name,month=record['symbol'],record['month']
    check(name in NAMES and month in (('2026-07',) if old else MONTHS['extension']), 'pair')
    filename=f'{name}-1h-{month}.zip'
    check(record['file']==filename and record['bars']==record['hours']==month_size(month),'metadata '+filename)
    check(record['inactive']==([] if old else 0), 'inactive '+filename)
    check(isinstance(record['sha256'],str) and (old or isinstance(record['checksum_sha256'],str)))
    archive=read(folder/filename,record['sha256'],250_000)
    side=read(folder/(filename+'.CHECKSUM'),None if old else record['checksum_sha256'],220)
    return decode(archive,side,name,month),dict(zip=sha(archive),side=sha(side),hours=month_size(month))


def july(pins):
    """All July rows must match the earlier binary record, regardless of how many are needed by rule 11."""
    arch=WORK/'pip-leap/architecture'
    index=json.loads(read(arch/'manifest.json',EARLIER))
    old=earlier_segment(pins,ts('2026-07'),ts('2026-08'))
    receipts={}
    for name in NAMES:
        row,=[r for r in index['sources'] if r['symbol']==name and r['month']=='2026-07']
        folder=WORK/'pip-eight-evidence/macro-archive' if name=='BTCUSDT' else arch/'archive'
        data,receipts[name]=unpack(folder,row,True)
        check(len(data)==len(old[name])==744 and
              all(BAR.pack(*a)==BAR.pack(*b) for a,b in zip(data,old[name],strict=True)), 'July '+name)
    return {name:old[name][-168:] for name in NAMES},dict(sha=EARLIER,rows=7*744,files=receipts)


def extension(digest,warm):
    check(re.fullmatch('[0-9a-f]{64}',digest), 'archive seal')
    doc=json.loads(read(EXT/'Manifest.json',digest))
    check(doc['complete'] is True, 'operator did not certify the complete archive')
    pairs={(r['symbol'],r['month']):r for r in doc['sources']}
    check(len(doc['sources'])==len(pairs)==28 and set(pairs)=={(s,m) for s in NAMES for m in MONTHS['extension']},
          'incomplete or duplicate source')
    bars={s:list(warm[s]) for s in NAMES}
    output={}
    for name in NAMES:
        check(len(bars[name])==168)
        for m in MONTHS['extension']:
            values,output[name+'|'+m]=unpack(EXT,pairs[(name,m)])
            bars[name].extend(values)
        check(len(bars[name])==168+2928)
    return bars,dict(manifest=digest,raw=output,rows=7*2928)
