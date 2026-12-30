from tape import *
from rules import row
def moodseries(blob):
    reader=csv.reader(io.StringIO(blob.decode('ascii')))
    ok(next(reader)==['t','value'])
    table={}
    for d,val in reader:
        d,val=int(d),int(val)
        ok(0<=val<=100 and d%86400==0 and d not in table)
        table[d]=val
    ok(len(table)==882 and max(table)==ts('2026-12')-86400 and min(table)==ts('2024-07'))
    return table
def feature(x,j,i):
    ok(168<=i<=x.n)
    h=[ST.unpack_from(x.data,(j*x.n+k)*ST.size)for k in range(i-168,i)]
    return row(h)
def features(x,mood):
    for i in range(168,x.n,6):
        # i is the decision hour. i-1 is the most recent COMPLETED candle.
        t=x.start+3600*i
        yield canon([i,mood.get(t//86400*86400-86400),[feature(x,j,i)for j in range(7)]])
def build_feats(name):
    m=get(ROOT/'teams/mood/daily.csv')
    doc=sha(get(DATA/(name+'.json')))
    x=Tape(name,doc)
    try:
        buf=b''.join(features(x,moodseries(m)))
    finally:x.close()
    y=write(DATA/(name+'.jsonl'),buf)
    print(name,doc,sha(m),y,len(buf))
if __name__=='__main__':build_feats(sys.argv[1])
