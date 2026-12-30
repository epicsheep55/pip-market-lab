"""Display-only spread and quoted capacity. No new fills and no later data calls."""
from decimal import Decimal as D, ROUND_HALF_UP, localcontext
from pathlib import Path
from fractions import Fraction
from hashlib import sha256
import json
import runpy

P=Path(__file__).resolve().parent
V=runpy.run_path(str(P/'evidence.py'))


def display(x):
    with localcontext() as ctx:
        ctx.prec=80
        p=x['p']
        bid,ask=D(p['bid']),D(p['ask'])
        delta=ask-bid
        formatted=(20000*delta/(ask+bid)).quantize(D('0.000001'),rounding=ROUND_HALF_UP)
        # Round only this table, never the sizing inputs. Verify by integer ratio.
        ratio=Fraction(delta)*20000/Fraction(ask+bid)
        assert (ratio*1_000_000+Fraction(1,2))//1==int(formatted*1_000_000)
        return dict(market=p['market'],source_us=x['source_ns']//1000,age_ns=x['age_ns'],
                    spread_usd=str(delta),spread_bps_midpoint=str(formatted),
                    displayed_bid_value_usd=format(bid*D(p['bid_size']),'f'),
                    displayed_ask_value_usd=format(ask*D(p['ask_size']),'f'))


def report():
    stop=V['decode']((P/'End.json').read_bytes())
    first=V['read']('FirstBook.json',V['FIRST'])
    second=V['read']('SecondBook.json',stop['second_sha256']) if stop['second_sha256'] else None
    values={}
    for name,data in (('First',first),('Second',second)):
        out=V['checked'](data,name)
        values[name]=[display(b) if not b['issue'] else dict(market=m,unavailable=b['issue'])
                      for m,b in out.items()]
    return dict(research_only=True,orders=0,venue='Bitstamp',currency='USD',
                scope='Top quoted level at each exchange snapshot. No guaranteed size or fills.',
                observations=values)


if __name__=='__main__':
    print(json.dumps(report(),sort_keys=True,allow_nan=False))
