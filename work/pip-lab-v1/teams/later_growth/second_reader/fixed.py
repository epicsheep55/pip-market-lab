"""Bounded local inputs. No extension read is reachable in the dry run."""
import calendar
import csv
from hashlib import sha256
import io
import json
from math import isfinite
from pathlib import Path
import struct
import sys
import zipfile

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
BASE = LAB / 'teams/growing_book/second_reader'
PREVIOUS = {'source.py': '0e341b2bdf57631cf2c516714147a814f6f3ac1bf415257a4314b54453fd8b09',
            'reconstruct.py': '14d7b631d8fb7f69be8c39d5160c8b0dfaaf47d03ef895c8341918d5621607a2',
            'verify.py': '5e5bde35776ebe3c0ee268627d0b84c165a0957d98e4e44a5b6385cf974d6c33'}
HISTORICAL = '9df64cbf9f48ba9bf3360502f0b8e34e6f7ea5a3b526c0e55ac37c2891229eab'
CALENDARS = '690b3c02b6f29062dd7b21a43bf9bf4eb3b7ec60dc5c88ab891c22322e32d51d'
SYMBOLS = ('BNBUSDT','BTCUSDT','ETHUSDT','SOLUSDT','TAOUSDT','XRPUSDT','ZECUSDT')
MONTHS = ('2026-08','2026-09','2026-10','2026-11')


def require(condition, label):
    if not condition:
        raise ValueError(label)


def digest(blob):
    return sha256(blob).hexdigest()


def read(path, key):
    require(path.resolve() == path and not path.is_symlink(), 'unexpected path ' + path.name)
    require(isinstance(key,str) and len(key)==64 and all(ch in '0123456789abcdef' for ch in key), 'bad digest')
    raw = path.read_bytes()
    require(digest(raw) == key, 'digest mismatch ' + path.name)
    return raw


for script, expected in PREVIOUS.items():
    read(BASE/script, expected)
sys.path.insert(0,str(BASE))
import source as orig
import reconstruct as previous
import verify as evidence
for module in (orig, previous, evidence):
    require(Path(module.__file__).resolve().parent == BASE, 'unexpected module')
orig.runtime()

HOUR = 3600
DAY = HOUR * 24
LEFT = orig.start(MONTHS[0])
RIGHT = orig.start('2026-12')


def dump(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(',',':'), allow_nan=False)+'\n').encode()


def save(filename, value):
    filename = HERE / filename
    require(filename.parent == HERE and filename == filename.resolve(),'bad output path')
    raw = dump(value)
    if not filename.exists():
        with filename.open('xb') as f:
            f.write(raw)
    require(filename.read_bytes() == raw,'saved evidence differs ' + filename.name)
    return digest(raw)


def metadata():
    protocol = json.loads(read(LAB/'protocol.json', orig.PROTOCOL))['data']
    require(protocol['start']==8_000_000 and protocol['periods']['majors'][-1]=='2026-08','baseline dates')
    for name, key in protocol['rules'].items():
        read(LAB/'engine'/name,key)
    source = protocol['sources']['majors']
    desc = json.loads(read(LAB/'inputs/majors.json',source['json']))
    require(desc['start']==orig.start('2024-07') and desc['end']==LEFT and desc['sha']==source['bin'],'history')
    require(tuple(desc['symbols'])==SYMBOLS and desc['group']=='majors','symbols')
    require(desc['hours']*HOUR==LEFT-desc['start'],'hours')
    return protocol, desc


def mood_data(protocol):
    stream = csv.reader(io.StringIO(read(LAB/'teams/mood/daily.csv',protocol['mood']).decode('ascii')))
    require(next(stream)==['t','value'],'sentiment header')
    mood = {}
    for row in stream:
        t, value = map(int,row)
        require(t not in mood and orig.start('2024-07')<=t<RIGHT and t%DAY==0 and 0<=value<=100,'sentiment timing')
        mood[t] = value
    require(set(range(orig.start('2024-07'),RIGHT,DAY))-mood.keys()=={1729900800},'unexpected sentiment dates')
    return mood


def old_market(protocol, desc):
    tape = read(LAB/'inputs/majors.bin',protocol['sources']['majors']['bin'])
    items = struct.iter_unpack('<7d',tape)
    market = {s:{} for s in SYMBOLS}
    for s in SYMBOLS:
        for tick in range(desc['start'],desc['end'],HOUR):
            o,h,l,c,q,n,buy = next(items)
            require(0<l<=min(o,c)<=max(o,c)<=h and n>0 and q>0 and 0<=buy<=q,'old market fields')
            market[s][tick]=(o,h,l,c,q,n,buy)
    require(next(items,None) is None,'extra history')
    return market


def required_entries():
    return {(ticker,m):f'{ticker}-1h-{m}.zip' for ticker in SYMBOLS for m in MONTHS}


def validate_index(doc):
    require(doc['complete'] is True and len(doc['sources'])==28, 'incomplete universe')
    keys = required_entries()
    index = {}
    for record in doc['sources']:
        key = record['symbol'],record['month']
        require(key not in index and key in keys and record['file']==keys[key], 'duplicate or missing ticker-month')
        y,m=map(int,key[1].split('-'))
        hours=calendar.monthrange(y,m)[1]*24
        require(record['hours']==record['bars']==hours and record['inactive'] in (0,[]),'incomplete source hours')
        index[key]=record
    require(index.keys()==keys.keys(), 'incomplete manifest')
    return index


def parse_month(entry, raw, sidecar):
    name=entry['file']
    require(0<len(raw)<=250000 and 0<len(sidecar)<=220,'input size')
    require(digest(raw)==entry['sha256'] and digest(sidecar)==entry['checksum_sha256'],'source digest')
    require(sidecar.decode('ascii').split()==[entry['sha256'],name],'checksum sidecar')
    with zipfile.ZipFile(io.BytesIO(raw),mode='r') as packed:
        target=name[:-4]+'.csv'
        require(packed.namelist()==[target] and packed.infolist()[0].file_size<=350000,'archive contents')
        payload=packed.read(target)
    stream=csv.reader(io.StringIO(payload.decode('ascii')))
    prices={}
    first=orig.start(entry['month'])
    for i,r in zip(range(entry['hours']),stream,strict=True):
        tick = first+i*HOUR
        require(len(r)==12 and int(r[0])==tick*1_000_000 and int(r[6])==(tick+HOUR)*1_000_000-1,
                'timestamp continuity '+name)
        o,h,l,c,base,quote,taker,buy=[float(r[j]) for j in (1,2,3,4,5,7,9,10)]
        trades=int(r[8])
        require(all(map(isfinite,(o,h,l,c,base,quote,taker,buy))), 'invalid numeric data')
        require(0<l<=min(o,c)<=max(o,c)<=h and min(base,quote,trades)>0,'bad active prices '+name)
        require(0<=taker<=base and 0<=buy<=quote and .999*l*base<=quote<=1.001*h*base,'bad volume '+name)
        prices[tick]=(o,h,l,c,quote,float(trades),buy)
    return prices


def released_tape(manifest_sha):
    # Called only after an explicit release and verification of the frozen reproduction.
    folder = LAB/'later_archive'
    manifest=json.loads(read(folder/'Manifest.json',manifest_sha))
    index=validate_index(manifest)
    data={s:{} for s in SYMBOLS}
    for key in required_entries():
        entry=index[key]
        name=entry['file']
        raw=read(folder/name,entry['sha256'])
        verify=read(folder/(name+'.CHECKSUM'),entry['checksum_sha256'])
        bars=parse_month(entry, raw, verify)
        require(not (bars.keys() & data[key[0]].keys()),'repeated hour')
        data[key[0]].update(bars)
    complete=set(range(LEFT,RIGHT,HOUR))
    require(all(v.keys()==complete for v in data.values()),'coverage')
    return data
