"""Independent arithmetic and classifications from saved public records only."""
from pathlib import Path
from decimal import Decimal as D
from hashlib import sha256
import json,re

ROOT=Path(__file__).resolve().parents[2]
PAPER=ROOT/'operator/paper'
PINS={'intraday':'31d8a9d24bd351d5cc6d6b9ea41fba62fdf2a271b0b54bc381a51fe5f31b7747',
      'funds':'2bc967ef384e8f63350fd9fe60f5ebb227a72de81dcdcf2f4f6aaff681d168dc',
      'post':'e62f685eb230e9b899d02e75ca292ce566c3ee086edeea48d52f709e659da23e',
      'listings':'98af5817bced9ad9c9739c2592c3bd0e576c8fa6ff0f0ef6d3a363ba402318b2'}

def read(path,k):
    raw=path.read_bytes()
    assert sha256(raw).hexdigest()==PINS[k],path
    return raw

def compute():
    a=json.loads(read(PAPER/'AppMovers.json','intraday'))
    b=json.loads(read(PAPER/'close/Movers.json','post'))
    assert a['asof_utc']=='2026-12-30T17:34:00.124086438Z'
    assert b['asof_utc']=='2026-12-30T21:02:00.137146817Z'
    metadata=read(ROOT.parent/'world33/dataset/first/rows.jsonl','listings')
    equities={r['symbol'] for l in metadata.splitlines() if (r:=json.loads(l))['venue']=='XNAS'
              and r['provider']=='nasdaq' and r['kind']in ('common','adr')}
    def five(s):
        assert s['orders']==0 and s['research_only'] and s['market']=='stocks'
        out={}
        for side,sign in (('gainers',1),('losers',-1)):
            chosen=[r for r in s[side]if r['symbol']in equities][:5]
            assert len(chosen)==5
            for row in chosen:
                assert D(row['price'])>0 and sign*D(row['percent_change'])>0
                out[row['symbol']]=row
        assert len(out)==10
        return out
    early,late=map(five,(a,b))
    assert list(late)=='DFLI CYCU JLHL INTZ FLL LXEH WXM LNKS JEM SXTC'.split()
    day={s:dict(price=q['price'],change=f"{D(q['percent_change']):+.2f}%")for s,q in late.items()}
    since={s:dict(price=q['price'],earlier=early[s]['price'],
           change=f"{D(q['price'])/D(early[s]['price'])-1:+.2%}")for s,q in late.items()if s in early}
    assert len(since)==8 and since['DFLI']['change']=='-5.68%'
    return {'day':day,'since':since}

def validate(rows,expected):
    symbols=[r['sym']for r in rows]
    assert len(symbols)==len(expected) and set(symbols)==set(expected),('row membership',symbols)
    ordering=list(expected)
    if len(rows)==8:ordering.sort(key=lambda s:D(expected[s]['change'][:-1]),reverse=True)
    assert symbols==ordering,('ranking order',symbols)
    for row in rows:
        s=row['sym']; actual=expected[s]
        text=' '.join(row['text'].replace('−','-').replace('–','-').split())
        assert row['ticker']==s,(s,'ticker missing')
        assert re.match(r'^'+re.escape(s)+r'(?:\s|$)',text),(s,'name joined to symbol in rendered text')
        direction='up' if actual['change'].startswith('+')else'down'
        assert {'up','down'}&set(row['direction'].split())=={direction},(s,'visual direction')
        percentages=re.findall(r'[+-]?\d+(?:\.\d+)?%',text)
        assert percentages==[actual['change']],(s,'wrong signed percentage',percentages,actual['change'])
        amounts=[D(v.replace(',',''))for v in re.findall(r'\$\s*(\d[\d,]*(?:\.\d+)?)',text)]
        if not amounts:
            amounts=[D(x)for x in row['cells']if re.fullmatch(r'\d+(?:\.\d+)?',x)]
        reference=[D(actual['price'])]
        if 'earlier'in actual:reference.insert(0,D(actual['earlier']))
        assert amounts==reference,(s,'price order or precision',amounts,reference)

def headline(info,expected):
    records=json.loads(read(PAPER/'close/Funds.json','funds'))
    assert records['orders']==0 and records['research_only']
    funds={r['fund']:r for r in records['changes']}
    assert [x[0]for x in info['funds']]==['SPY','QQQ','IWM','SMH','BUG']
    for name,signed,cls in info['funds']:
        row=funds[name]
        change=D(row['close_usd'])/D(row['earlier_close_usd'])-1
        assert signed.replace('−','-')==f'{change:+.2%}'
        assert cls==('up'if change>0 else'down')
    a,b=expected['day']['DFLI'],expected['since']['DFLI']
    assert info['code']=='DFLI' and info['moves']==[[a['change'],'up'],[b['change'],'down']]
    assert [D(x)for x in re.findall(r'\$(\d+(?:\.\d+)?)',info['box'])]==[D(b['earlier']),D(b['price'])]
    assert '12:34' in info['box'] and '16:02' in info['box']

if __name__=='__main__':print(json.dumps(compute(),indent=2))
