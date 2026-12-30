"""Summarize integrity only. No downstream data redistribution and no simulated depth without a snapshot."""
import json,sys,hashlib
from collections import Counter
from pathlib import Path
from decimal import Decimal as D
from datetime import datetime
from itertools import groupby
F=Path(__file__).resolve().parent
sys.path.insert(0,str(F))
from archive import confirm,h
def run():
    files=[F/'zstd-orderbook.json',F/'zstd-trades.json',F/'archive.py',F/'Plan.md',F/'review.py',F.parent/'source/Stop.json']
    meta={p.name:h(p.read_bytes())for p in files}
    assert meta['Stop.json']=='9ca897edd499a5a5a8e80a92f97c8b5ba1bf2da629e06fcd200dba1dcd734ccc'
    condition=json.loads(files[-1].read_bytes())['hour']['binance']
    level=D(condition['stop'])
    assert level==D('150.37945')
    left=int(datetime.fromisoformat(condition['trigger']).timestamp())*1000
    right=left+3600*1000
    buy=confirm('trades').read(use_threads=False)
    assert buy['symbol'].unique().to_pylist()==['ZECUSDT']
    stamps,received,prices,ids,events=[buy[k].to_pylist()for k in ['trade_time','received_time','price','trade_id','event_time']]
    assert len(stamps)==len(set(ids))==ids[-1]-ids[0]+1
    assert all(b==a+1 for a,b in zip(ids,ids[1:]))
    assert all(a==sorted(a)for a in [stamps,received])
    assert left<=stamps[0]<=stamps[-1]<right
    levels=[D(p)for p in prices]
    assert [levels[0],max(levels),min(levels),levels[-1]]==list(map(D,condition['ohlc']))
    hit=[j for j,p in enumerate(levels)if p<=level]
    i=hit[0]
    assert sum(p>level for p in levels[:i])==i
    costs=dict(trades=len(levels),at_or_below=len(hit),preceding=i,same_ms=stamps.count(stamps[i]),
          first_in_ms=i-stamps.index(stamps[i])+1,first_ms_in_hour=stamps[i]-left,
          event_delay_ms=events[i]-stamps[i],received_delay_ns=received[i]-stamps[i]*1000000,hourly_agreement=True)
    depth=confirm('orderbook').read(columns=['symbol','event_type','last_update_id','first_update_id','final_update_id','event_time','received_time'],use_threads=False)
    assert depth['symbol'].unique().to_pylist()==['ZECUSDT']
    assert depth['event_type'].unique().to_pylist()==['update']
    assert depth['last_update_id'].null_count==depth.num_rows
    rows=zip(*[depth[k].to_pylist()for k in ('first_update_id','final_update_id','event_time','received_time')])
    last=None
    n=0
    earlier=0
    for (a,b,t,r),g in groupby(rows):
        assert (last is None or a==last+1)and a<=b
        assert left*10**6<=r<right*10**6
        n+=1
        earlier+=t<left
        last=b
    assert n==35621 and earlier==2
    result=dict(files=meta,integrity=costs,book=dict(updates=n,snapshots=0,adjacent_ids_checked=n-1,
        before_hour=earlier,rows=depth.num_rows,depth_tests=0,required=2,issue='no opening state'),execution_known=False,new_pairs=0)
    return result
if __name__=='__main__':
    mode,=sys.argv[1:]
    assert __debug__ and mode in ('save','verify')
    a=run()
    out=(json.dumps(a,indent=2,sort_keys=True)+'\n').encode()
    target=F/'Integrity.json'
    if mode=='save':
        with target.open('xb')as f:f.write(out)
    assert target.read_bytes()==out
    print(h(out),a['integrity'],a['book'])
