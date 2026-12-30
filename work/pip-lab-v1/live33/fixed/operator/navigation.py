"""Clarify immutable historical observations, retaining the pre-navigation hash as a check."""
from pathlib import Path
from hashlib import sha256
import os,sys,json
HERE=Path(__file__).resolve().parent
MAP=HERE.parents[4]/'outputs/Pip-Strategies/Roadmap.html'
prior='fc097d34c52876fa00ef9a6969104ea79bcf693d16ebb175d60483ac6b2f3219'
labels=[
('>30 Dec · 12 scans ↗</a>','>Earlier 12 watch-only scans ↗</a>'),
('>Latest evidence</b>','>Saved evidence</b>'),
('What happened in the latest sample?','What happened in the 01:00–01:30 UTC sample?'),
('"Read the latest market check"','"Read the 01:00–01:30 UTC market check"')]
def convert(body,exchange):
    for a,b in exchange:
        x,y=a.encode(),b.encode()
        if body.count(x)!=1 or y in body:raise ValueError('historical labels changed')
        body=body.replace(x,y)
    return body
def original(body):
    if sha256(body).hexdigest()==prior:return body
    restored=convert(body,[(b,a) for a,b in labels])
    if sha256(restored).hexdigest()!=prior:raise ValueError('page changed')
    return restored
if __name__=='__main__':
    raw=MAP.read_bytes()
    old=original(raw)
    change=convert(old,labels)
    if sys.argv[1]=='correct' and raw==old:
        stage=MAP.with_name('.pip-date-185.tmp')
        with stage.open('xb')as f:
            f.write(change)
            f.flush()
            os.fsync(f.fileno())
        if MAP.read_bytes()!=old or stage.read_bytes()!=change:raise ValueError('concurrent edit')
        os.replace(stage,MAP)
    if MAP.read_bytes()!=change:raise ValueError('receipt mismatch')
    print(sha256(change).hexdigest())
