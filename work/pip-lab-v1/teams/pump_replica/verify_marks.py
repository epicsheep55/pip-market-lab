"""Separate, local-only reconstruction of the two reference prices. No parent code imports."""
from datetime import UTC,datetime
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import csv
import io
import json
import re
from lock import HERE,LAB,check,keep,seal,sha


def verify():
    pinned = seal()
    supplied = json.loads((LAB/'pump_trial'/'Marks.json').read_bytes())
    cached = LAB.parents[1]/'tmp'/'pip63-sample'
    name = 'SOLUSDC-1m-2026-10-15.zip'
    path = cached/name
    checksum = cached/(name+'.CHECKSUM')
    check(path.stat().st_size<150000 and checksum.stat().st_size<200,'cache size')
    check(sha(checksum)==supplied['checksum'],'checksum file')
    pair = checksum.read_text(encoding='ascii').split()
    check(pair==[sha(path),name] and pair[0]==supplied['archive'],'published checksum')
    with ZipFile(path) as z:
        file, = z.infolist()
        check(file.filename==name[:-4]+'.csv' and file.file_size<600000,'bounded CSV')
        content = z.read(file)
    check(sha256(content).hexdigest()==supplied['contents'],'CSV bytes')
    first = int(datetime(2026,10,15,tzinfo=UTC).timestamp())*1_000_000
    minutes = active = 0
    selected = {}
    for i,r in enumerate(csv.reader(io.StringIO(content.decode('ascii')),strict=True)):
        check(len(r)==12 and all(re.fullmatch(r'[0-9]+(?:\.[0-9]+)?',s) for s in r),'numeric bar')
        opening,ending = int(r[0]),int(r[6])
        check(opening==first+i*60_000_000 and ending-opening==59_999_999,'timestamp')
        o,h,l,c = [Fraction(v) for v in r[1:5]]
        check(0<l<=o<=h and l<=c<=h,'positive OHLC range')
        traded = int(r[8])>0 and Fraction(r[5])>0 and Fraction(r[7])>0
        active += traded
        minutes += 1
        if i in (23*60+19,23*60+34):
            label = 'buy' if i==23*60+19 else 'sell'
            check(traded,'empty mark')
            selected[label] = dict(minute=i,end_us=ending,price=r[4],trades=int(r[8]))
    check(minutes==1440==supplied['rows'] and selected==supplied['marks'],'marks')
    return dict(source=supplied['source'],seal=pinned,driver=sha(HERE/'verify_marks.py'),archive=sha(path),
                checksum_file=sha(checksum),contents=supplied['contents'],ordered_minutes=minutes,
                minutes_with_trades_and_positive_volumes=active,marks=selected,
                limits='Offline checksum comparison only. These closes are conversion assumptions.')


if __name__=='__main__':
    print(keep(HERE/'marks_check.json',verify(),True))
