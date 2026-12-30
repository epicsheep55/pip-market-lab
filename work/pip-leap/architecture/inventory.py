"""Check coverage without exposing market outcomes."""
import calendar,csv,hashlib,io,zipfile
from pathlib import Path
from datetime import datetime,timezone
from collections import defaultdict
HOME=Path(__file__).resolve().parent
P=HOME.parent.parent/'pip-eight-evidence'
SYM='BONK JUP ORCA PYTH RAY SOL WIF'.split()
MONTHS=tuple(f'{y}-{m:02d}'for y in (2025,2026)for m in range(1,13) if (y,m)<=(2026,11))
def verified(symbol,mon,kind):
    ismacro=symbol=='BTC';counter='USDT'if ismacro else kind;spot='1h'if ismacro else '5m'
    loc='macro-archive' if ismacro else 'candles' if kind=='USDC'else 'sibling-archive'
    root=P/loc
    name=f'{symbol}{counter}-{spot}-{mon}'
    if not(root/(name+'.zip')).is_file()and symbol=='SOL'and kind=='USDT':
        name=f'SOLUSDT-1h-{mon}';root=HOME/'archive';spot='1h'
    p=root/(name+'.zip')
    if not p.is_file():raise FileNotFoundError(name)
    blob=p.read_bytes()
    digest,filename=Path(str(p)+'.CHECKSUM').read_text().split()
    if hashlib.sha256(blob).hexdigest()!=digest or filename!=p.name:raise ValueError('identity')
    with zipfile.ZipFile(io.BytesIO(blob))as z:
        if z.namelist()!=[name+'.csv'] or z.infolist()[0].file_size>4000000:raise ValueError('identity')
        raw=z.read(z.namelist()[0])
    return name,digest,spot,csv.reader(io.StringIO(raw.decode('ascii')))
def coverage():
    for symbol in SYM+['BTC']:
        h=defaultdict(int);tot=0;recent=0;first=0;final=0
        for m in MONTHS:
            name,digest,bar,rows=verified(symbol,m,'USDC')
            for row in rows:
                t=int(row[0])//1000000
                v=int(row[8])>0 and float(row[7])>0
                h[t//3600]+=int(v);tot+=1
                if not v:
                    recent+=1;first+=int(t%3600==0);final+=int(t%3600==3300)
        print(symbol,'bars',tot,'inactive',recent,'hours',len(h),'inactive hours',sum(x==0 for x in h.values()),'inactive first/last segments',first,final,flush=True)
if __name__=='__main__':coverage()
