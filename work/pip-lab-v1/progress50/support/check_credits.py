"""Reconstruct the raw price change at the original quantity and compare the independent intervals."""
from pathlib import Path
from datetime import datetime
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from credits import *
def measure():
    assert hashed(DIR/'Credits.json')=='c1ab20663526e2d751315258a178c05cdcd81dcc52a52d55f027b3aab919ea82'
    assert hashed(DIR/'Credits.csv')==data(DIR/'Credits.json')['results']
    for f,h in data(DIR/'Credits.json')['files'].items():assert hashed(DIR/f)==h
    for fp in ('Receipt.json','Limited.json'):
        for name,h in data(DIR/fp)['files'].items():assert hashed(DIR/name)==h
    peer=HERE/'costs/round12/Refund.csv'
    full_book,terms,_,_=module['inputs']()
    all_prices,meta=history.other()
    assert json.loads(pack(meta))==data(HERE/'transfer/Receipt.json')['extra_archive']
    early=history.slice_market(all_prices,*EARLY,v)
    del all_prices
    records=Counter()
    stop_count=0
    reviewed=set()
    for f,field,key in [('Sales.csv','strategy','plurality'),('Limited-sales.csv','omitted','ZEC')]:
        for x in rows(DIR/f):
            if x[field]!=key or x['micro'] not in ('0','200'):continue
            sql=(f,x['period'],x['micro'],x['decision'])
            assert sql not in reviewed
            reviewed.add(sql)
            e,t=[int(datetime.fromisoformat(x[k]).timestamp()) for k in ('entry','exit')]
            assert t>=e and e+24*3600>=t
            s=x['symbol']
            book=(early if x['period']=='early' else full_book)[s]
            threshold=D(x['buy'])*D('0.85')
            assert all(book[h].l>threshold for h in range(e,t,3600))
            raw=book[t].o
            if t<e+24*3600:
                assert x['reason']=='stop' and book[t].l<=threshold
                raw=min(raw,threshold)
                stop_count+=1
            else:assert x['reason']=='time'
            purchase=book[e].o
            assert raw>=D(x['sell']) and purchase<=D(x['buy'])
            change=(raw-purchase)*D(x['units'])
            assert change==D(x['gross'])
            records[x['period'],x['micro'],s,key]+=change
    byscope={'all':'plurality','drop_top':'drop_best_net','blocked_zec':'ZEC_unavailable'}
    forecasts={(r['period'],r['micro'],r['scope']):r for r in rows(peer)}
    assert len(forecasts)==16
    status=Counter()
    for r in rows(DIR/'Credits.csv'):
        k=byscope[r['case']]
        peer_row=forecasts.pop((r['period'],r['micro'],k))
        assert r['omit']==peer_row['dropped'] and int(r['n'])==int(peer_row['sales'])
        for name in ('net','commission','fixed'):assert D(r[name])==D(peer_row[name])
        assert D(r['refund_charges'])-8==D(peer_row['net_after_fees'])
        assert D(peer_row['price_effect_low'])<=D(r['adverse'])<=D(peer_row['price_effect_high'])
        assert D(peer_row['net_after_all_low'])<=D(r['gross'])<=D(peer_row['net_after_all_high'])
        scenario='ZEC' if k=='ZEC_unavailable'else 'plurality'
        moved=sum(records[r['period'],r['micro'],s,scenario]for s in v.TICKERS if s!=r['omit'])
        assert moved==D(r['gross'])
        status[peer_row['all_cost_status']]+=1
        for field in ('cash','refund_charges','refund_all'):status['below_'+field]+=int(D(r[field])<8)
    assert not forecasts
    return dict(program=hashed(DIR/'check_credits.py'),analysis=hashed(DIR/'Credits.json'),independent=hashed(peer),
           verified_records=len(reviewed),stops_in_records=stop_count,results=status)
if __name__=='__main__':
    command,=sys.argv[1:]
    assert command in ('save','verify')
    report=measure()
    print(keep(DIR/'CostCheck.json',pack(report),command=='save'),report)
