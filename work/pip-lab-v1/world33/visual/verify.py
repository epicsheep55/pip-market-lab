"""Portable read-only verification of the release and saved browser evidence. Python 3.12."""
import json
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from struct import unpack

HERE=Path(__file__).resolve().parent
ORIGINAL="09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21"
OUTPUT="1907120c35e99aaa3e22f1f6a83ca5e2b635cd56285f3a65dffda6399b900386"


def load(filename):
    return run_path(str(HERE/filename))


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def verify():
    assert __debug__, "Run with assertions enabled"
    owners=json.loads((HERE/'Owners.json').read_bytes())
    assert len(owners)==3 and {x['id'] for x in owners}=={'visual','precision','critic'}
    assert all((HERE/x['file']).is_file() and x['task'] for x in owners)
    source=HERE.parent/'operator/Listings.json'
    assert digest(source)==ORIGINAL
    data=json.loads(source.read_bytes())
    prior=json.dumps(data,ensure_ascii=False)
    page=HERE/'Stocks.html'
    assert digest(page)==OUTPUT
    renderer=load('render.py')
    render=renderer['render']
    assert render(data).encode('utf8')==page.read_bytes()
    norm=renderer['normalize'](data)
    assert json.dumps(data,ensure_ascii=False)==prior
    assert norm['mode']=='observed' and norm['generated_utc']==data['generated_utc']
    rows=norm['rows']
    fields="source issuer_id name symbol country venue kind isin price currency price_kind price_source asof".split()
    direct=fields+"sector sector_source revenue_usd revenue_source revenue_period timing".split()
    assert all(all(r.get(k)==s.get(k) for k in direct) for r,s in zip(data['rows'],rows,strict=True))
    assert all((str(r['volume']) if r.get('volume') is not None else None)==s['volume']
               for r,s in zip(data['rows'],rows,strict=True))
    # Previous SEC references are not prior market closes.
    assert sum(r.get('prior') is not None for r in data['rows'])==1577
    assert all(r['price_source']=='sec_ftd' and r['price_kind']=='reference'
               for r in data['rows'] if r.get('prior') is not None)
    assert all(r['prior'] is None and r['prior_asof'] is None for r in rows)
    independently_linked=load('samples.py')['observed'](True)
    signature=lambda seq:Counter(tuple(r.get(k) for k in fields) for r in seq)
    assert signature(independently_linked['rows'])==signature(rows)
    assert len(rows)==11624 and len({r['country'] for r in rows})==18
    assert Counter(r['group'] for r in rows)=={'market':1368,'other':3517,'unpriced':6739}
    assert Counter(r['source'] for r in rows)=={'openfigi_xtae':537,'us_directory':8852,'openfigi_regions':829,'twse':1406}
    assert sum(r['asof'] is None for r in rows)==6701
    assert sum(r['sector_source']=='sec_fsds_2026q3' for r in rows)==5263
    assert all(r['currency']=='TWD' and r['asof']=='2026-12-30' and r['source']=='twse' for r in rows if r['group']=='market')
    assert all(r['currency']=='USD' and r['asof'].startswith('2026-11-') and r['price_source']=='sec_ftd'
               for r in rows if r['group']=='other')
    revenue=load('precision/revenue.py')
    totals,covered=revenue['reconcile']()
    sales={revenue['key'](r):r for r in rows if r.get('revenue_usd')}
    assert covered.keys()==sales.keys() and len(sales)==62
    assert all((r['revenue_usd'],r['period'])==(sales[k]['revenue_usd'],sales[k]['revenue_period']) for k,r in covered.items())
    assert totals['comparable_issuers']==61 and totals['unmeasured_listings']==3108
    below=[r for r in sales.values() if Decimal(r['revenue_usd'])<10**8]
    assert len(below)==len({r['issuer_id'] for r in below})==23
    assert Counter(r['group'] for r in below)=={'other':15,'unpriced':8}
    challenge=load('critic/review.py')
    observed=challenge['file_report'](page)
    assert observed==('observed',dict(market=1368,other=3517,unpriced=6739,total=11624))
    probes=challenge['run'](render)
    assert probes['invalid_revenue_suppressed']==75 and probes['blocked_link_changes']==18
    sample=HERE/'Synthetic.html'
    assert render(load('precision/fixtures.py')['make']()).encode('utf8')==sample.read_bytes()
    assert challenge['file_report'](sample)==('synthetic',load('precision/verify.py')['run']())
    replay=json.loads((HERE/'QA.json').read_bytes())
    assert replay['input_sha256']==ORIGINAL and replay['files']['Stocks.html']==OUTPUT
    assert all(digest(HERE/k)==v for k,v in replay['files'].items())
    assert replay['external_requests']==replay['console_errors']==0 and len(replay['widths'])==21
    assert replay['observed']['filter_options']==51 and replay['observed']['under_100m']==[23,0,15,8]
    assert all(replay['observed'][k] for k in ['keyboard','nav','no_script'])
    assert replay['synthetic']['cases']==20 and replay['synthetic']['inert_markup']
    assert set(replay['screenshots'])=={'Phone.png','Desktop.png','Under100M.png','SyntheticDesktop.png','SyntheticPhone.png'}
    for name,v in replay['screenshots'].items():
        picture=HERE/name
        assert digest(picture)==v['sha256']
        assert unpack('>II',picture.read_bytes()[16:24])==(v['width'],v['height'])
    return dict(sha256=OUTPUT,counts=observed[1],sales=62,issuers=61,under_100m=23,filter_options=51,
                widths=21,tests=probes)


if __name__=='__main__':
    print(json.dumps(verify(),sort_keys=True))
