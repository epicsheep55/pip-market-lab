from tape import *
from features import build_feats
INPUT=ROOT/'teams/tape/output'
def eco(links):
    start=ts('2024-12');end=ts('2026-12')
    for sym in ECO:
        fn=sym+'.csv.gz'
        data=get(INPUT/fn)
        ok(sha(data)==links[fn])
        blob=bytearray(ST.size*((end-start)//3600))
        prev=0
        with gzip.open(io.BytesIO(data),'rt',encoding='ascii')as reader:
            lines=csv.reader(reader)
            ok(next(lines)==['t','o','h','l','c','q','n','b'])
            for row in lines:
                t=int(row[0])
                ok(t%3600==0 and t>prev)
                prev=t
                if not start<=t<end:continue
                o,h,l,c,q,n,b=map(float,row[1:])
                ok(all(math.isfinite(x)for x in (o,h,l,c,q,n,b)))
                ok(0<l<=min(o,c)<=max(o,c)<=h and min(n,q)>0 and n.is_integer()and 0<=b<=q)
                ST.pack_into(blob,((t-start)//3600)*ST.size,o,h,l,c,q,n,b)
        yield sym,blob
if __name__=='__main__':
    doc=get(INPUT/'SHA256SUMS')
    hashes={fn:h for h,fn in (s.split()for s in doc.decode().splitlines())}
    build('solana','2024-12','2026-12',eco(hashes),sha(doc))
    build_feats('solana')
