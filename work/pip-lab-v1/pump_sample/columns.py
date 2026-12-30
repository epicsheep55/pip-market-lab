"""Pin a projection by footer offsets. No signatures, wallet column or remote code."""
import sys,io
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from access import *
ROWS={'t':range(55,70),'d':[21]}
COLUMNS={'t':'ts slot idx seq venue failed mint pool migration_pool mayhem token_2022 side pool_base_mint pool_quote_mint fee_lamports tip_lamports multi_hop'.split(),
'd':'slot idx seq venue instruction event_n token_amount_exact quote_amount_exact r1_exact r2_exact r3_exact lp_fee_bps lp_fee protocol_fee_bps protocol_fee creator_fee_bps creator_fee cashback_bps cashback quote_with_lp_fee user_quote_amount'.split()}
PINS={'t':'bfadd5f80766cea41cd87de053c1e984188cca1d2b3500ca5044eee0813d797b',
'd':'9252c44454104c498b99cbd3ec85a2159ccbb183dc711578cbfe6023d02506b8'}
def span(col):
    p=col.dictionary_page_offset
    a=col.data_page_offset if p is None else p
    return a,a+col.total_compressed_size
def layout(k,online=False):
    m,h=meta(k,online)
    ck(h==PINS[k] and all(i in m.schema.names for i in COLUMNS[k]),'footer')
    intervals=[]
    for i in ROWS[k]:
        g=m.row_group(i)
        exclude=[span(g.column(j))for j,c in enumerate(m.schema.names)if c=='wallet']
        section=[]
        for name in COLUMNS[k]:
            a,b=span(g.column(m.schema.names.index(name)))
            ck(0<=a<b<=ASSETS[k][1] and b-a<=8_000_000)
            if section and a-section[-1][1]<=18000 and a>=section[-1][1]and b-section[-1][0]<=8_000_000 and not any(w<b and e>section[-1][0]for w,e in exclude):
                section[-1][1]=b
            else:section.append([a,b])
        for a,b in section:ck(not any(w<b and e>a for w,e in exclude))
        intervals+=section
    ck(all(x[1]<=y[0]for x,y in zip(intervals,intervals[1:])))
    return m,intervals
def prepare():
    chunks={k:layout(k)[1]for k in ROWS}
    size=sum(b-a for y in chunks.values()for a,b in y)
    count=sum(map(len,chunks.values()))
    ck(size<65_000_000 and count<=68,'download budget')
    return dict(files=ASSETS,revision=REV,bytes=size,ranges=count,footers=PINS,projected=COLUMNS,sections=chunks,
        method={x:sha((HERE/x).read_bytes())for x in ('columns.py','access.py','requirements.txt')},
        docs={x:sha((CACHE/x).read_bytes())for x in ('README.md','summary.json','receipt.json')})
def fetch(pin,online=False):
    p=prepare()
    ck(sha(encode(p))==pin,'plan')
    rows=[]
    for k,slots in p['sections'].items():
        for a,b in slots:
            bts=get(k,a,b,online=online)
            rows.append([k,a,b,sha(bts)])
    ck(sum(b-a for _,a,b,_ in rows)==p['bytes'])
    return dict(method=pin,ranges=rows)
class Projected(io.RawIOBase):
    def __init__(self,k):
        self.k=k
        self.pos=0
        self.n=ASSETS[k][1]
        self.metadata,self.slices=layout(k)
    def readable(self):return True
    def seekable(self):return True
    def seek(self,n,whence=0):
        self.pos=(0,self.pos,self.n)[whence]+n
        ck(0<=self.pos<=self.n)
        return self.pos
    def tell(self):return self.pos
    def read(self,n=-1):
        begin=self.pos
        end=begin+n
        for a,b in self.slices:
            if a<=begin<=end<=b:
                self.pos=end
                return get(self.k,a,b)[begin-a:end-a]
        raise ValueError(f'outside bounded projection {begin}:{end}')
def read(k):
    with Projected(k)as data:
        f=pq.ParquetFile(data,metadata=data.metadata,pre_buffer=False,buffer_size=0)
        for i in ROWS[k]:
            t=f.read_row_group(i,columns=COLUMNS[k],use_threads=False)
            ck(t.num_rows==data.metadata.row_group(i).num_rows and t.schema.names==COLUMNS[k])
            t.validate(full=True)
            yield t
def main(args):
    p=prepare()
    if args==['plan']:
        print('plan',save(HERE/'Projection.json',encode(p)),p['ranges'],p['bytes'])
    elif len(args)==2 and args[0]in('fetch','check'):
        z=fetch(args[1],args[0]=='fetch')
        print('ranges',save(HERE/'Inputs.json',encode(z)),len(z['ranges']))
    else:raise ValueError('invalid arguments')
if __name__=='__main__':main(sys.argv[1:])
