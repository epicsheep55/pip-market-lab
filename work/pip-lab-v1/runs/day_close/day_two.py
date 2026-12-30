"""Check the released public CSVs from displayed prices without the research code."""
import csv, hashlib, json, statistics as s
from decimal import Decimal as D, getcontext
from pathlib import Path
import sys
getcontext().prec=65
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
def check(ok):
    if not ok:raise ValueError('CSV mismatch')
def read(p):
    check(p.is_file()and p==p.resolve())
    with p.open(encoding="utf8",newline="")as f:return list(csv.DictReader(f))
def price(bid,ask,bps=20):
    return 100*(D(bid)*(10000-bps)/(D(ask)*10000)-1)
def check_value(v,z):
    check(abs(D(v)-z)<=D('0.000000005'))
def stats(q):
    def x(v):return str(round(v,8))
    return dict(n=len(q),positive=sum(v>0 for v in q),mean=x(s.mean(q)),median=x(s.median(q)),trim=x(s.mean(sorted(q)[:-1]))) if len(q)>1 else dict(n=len(q))
def compare(p):
    assert sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
    all_rows=read(p/'Markets.csv')
    pairs=read(p/'Matched.csv')
    book={r['symbol']:r for r in all_rows if r['sample']=='screen'}
    picks={r['symbol']:r for r in all_rows if r['sample']=='pilot'}
    check((len(book),len(picks),len(pairs),len(all_rows))==(326,8,120,334))
    check(all(D(q['original_minimum'])>D('0.82') for q in all_rows))
    for r in all_rows:
        check_value(r['first_day_net_pct'],price(r['second_bid'],r['original_ask']))
        if r['last_bid']:
            check_value(r['new_entry_net_pct'],price(r['last_bid'],r['second_ask']))
            if r['sample']=='pilot':check_value(r['hold_both_days_net_pct'],price(r['last_bid'],r['original_ask']))
        else:check(not r['new_entry_net_pct']and not r['hold_both_days_net_pct'])
    scores={}
    for bps in (20,0,50):
        left=[];right=[];gaps=[];groups={}
        for pair in pairs:
            a,b=(book[pair[k]]for k in ('leader','peer'))
            check(a['team']==b['team']==pair['team']and a['quote']==b['quote']and a['partner']==b['symbol']and b['partner']==a['symbol'])
            if a['last_bid']and b['last_bid']:
                u=price(a['last_bid'],a['second_ask'],bps)
                v=price(b['last_bid'],b['second_ask'],bps)
                if bps==20:check_value(pair['leader_minus_peer_pp'],u-v)
                left.append(u);right.append(v);gaps.append(u-v);groups.setdefault(a['team'],[]).append(u-v)
            else:check(pair['priced_together']=='no'and not pair['leader_minus_peer_pp'])
        scores[bps]=dict(gainers=stats(left),peers=stats(right),gap=stats(gaps),category_pp=str(round(s.mean(s.mean(v)for v in groups.values()),8))if groups else None)
    subset=[t for t in picks.values()if t['last_bid']]
    details=dict(first=stats([price(t['second_bid'],t['original_ask'])for t in subset]),
                 fresh=stats([price(t['last_bid'],t['second_ask'])for t in subset]),
                 held=stats([price(t['last_bid'],t['original_ask'])for t in subset]))
    return dict(scores=scores,watchlist_priced=sum(bool(t['last_bid'])for t in book.values()),earlier_eight=details,
        paths={n:hashlib.sha256((p/n).read_bytes()).hexdigest()for n in ('Markets.csv','Matched.csv','DayTwo.html','DayTwo.zip')})
if __name__=='__main__':
    data=compare(ROOT/'outputs/Pip-Leap/DayTwo')
    check(data==compare(ROOT/'work/pip-leap/architecture/second_move/stage'))
    b=(json.dumps(data,indent=2,sort_keys=True)+'\n').encode()
    f=HERE/'DayTwo.json'
    if not f.exists():
        with f.open('xb')as g:g.write(b)
    check(f.read_bytes()==b)
    print(hashlib.sha256(b).hexdigest(),data['scores'][20],data['earlier_eight'])
