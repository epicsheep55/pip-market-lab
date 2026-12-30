"""Exact same-mark bounds and incomplete arithmetic witnesses. Pure standard library."""
from fractions import Fraction as F
from hashlib import sha256
from math import ceil, floor
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
TRIAL=ROOT/'operator/trial02'
MILLION=10**6
BAND=F(103,100)
MINIMUM=F(95,100)

def source_check():
    import json
    manifest=ROOT/'operator/trial02.json'
    digest=lambda p:sha256(p.read_bytes()).hexdigest()
    assert digest(manifest)=='e18780133a9f52f95c71b879e39bf05c5a2494815548880fe36ce305a093dd04'
    pins=json.loads(manifest.read_bytes())
    for path in ['live/admission.py','live/routes.py','agents/proof.py','agents/trade.py',
                 'data/entry_quotes.py','data/select_preview.py','data/route_preview.py','core/models.py']:
        assert digest(TRIAL/path)==pins[path]
    for path,pin in {
        'operator/study/release.py':'4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897',
        'dataset/field/collector.py':'205554d8b1538b3b3ed04e3223f2405e601b4da931e1e3fc36490b48af1c8b7e',
        'routing/control/dispatcher.py':'0cf3d80ac1f59472fdd3fc8836aae873f0e2cf7e9f754a34a50eab06a34f3af9'
    }.items():
        assert digest(ROOT/path)==pin
    def contains(path,*tests):
        raw=' '.join((ROOT/path).read_text(encoding='utf8').split())
        assert all(text in raw for text in tests)
    contains('operator/trial02/live/admission.py',
             'order.raw * rate * units, 1_000_000 * spot','order.raw * spot * 1_000_000, units * rate',
             'numerator * D(".97") <= minimum * denominator','quoted * denominator <= numerator * D("1.03")')
    contains('operator/trial02/agents/proof.py','max(par, rate)','min(par, rate)',
             'fees = 2 * Decimal(str(p.gas_usd)) * 1_000_000','net < debit * Decimal(".95")')
    contains('operator/study/release.py',"self.next=minimum","if self.method=='Build':need(bps==75)",
             "type(bps) is int and 0<=bps<=75","if item.measure:detail.update(item.lot)")
    contains('routing/control/dispatcher.py',
             'abs(minimum * 10_000 - out * (10_000 - bps)) >= 10_000',
             'minimum * 10_000 < out * 9_925','validate_route_price(observed, c.mint_decimals, minimum')
    contains('operator/trial02/live/routes.py','minimum == (out * (10000 - slippage_bps) + 9999) // 10000')
    contains('operator/trial02/data/entry_quotes.py','elif not preview_point:',
             'if reference_guard is not None and (preview is not True or narrow_bridge)')
    return 11

def required(raw,fee,rate=F(1),floor_ratio=MINIMUM):
    assert F(995,1000)<=rate<=F(1005,1000)
    return ceil((raw*max(rate,1)*floor_ratio+2*fee)/min(rate,1))

def ceiling(raw,reported_bps=0):
    # The unrounded buy limit times the sell limit cancels the common price and conversion.
    # Buy minimum cannot exceed the buy quote. Allow the most favorable integer exit rounding.
    return ceil(floor(raw*BAND**2)*F(10000-reported_bps,10000))

def check_pair(raw,unit_price,buy_out,buy_min,sold,sell_out,sell_min,bps):
    if sold!=buy_min:return False
    if type(bps) is not int or bps not in (74,75):return False
    for target,nominal,minimum in [(F(raw,1)/unit_price,buy_out,buy_min),(sold*unit_price,sell_out,sell_min)]:
        if not all(type(v) is int and 0<v<2**64 for v in (nominal,minimum)):return False
        if not target*F(97,100)<=minimum<=nominal<=target*BAND:return False
        if minimum!=ceil(nominal*F(10000-bps,10000)):return False
        if abs(minimum*10000-nominal*(10000-bps))>=10000 or minimum*10000<nominal*9925:return False
    return True

def witness(raw,bps):
    # Each inner amount is integer base units. A unit_price is microdollars per raw token unit.
    mark,nominal=(F(4120),100) if raw==400000 else (F(1),610000)
    fraction=F(10000-bps,10000)
    lot=ceil(nominal*fraction)
    threshold=required(raw,20000)
    rows=[]
    for target in (threshold-1,threshold):
        quote=floor(target/fraction)
        assert ceil(quote*fraction)==target
        assert check_pair(raw,mark,nominal,lot,lot,quote,target,bps)
        assert not check_pair(raw,mark,nominal,lot,lot+1,quote,target,bps)
        assert not check_pair(raw,mark,nominal,lot,lot,quote,target+1,bps)
        rows.append(dict(sale_nominal=quote,sale_minimum=target,retains_95=target-40000>=raw*MINIMUM))
    assert [r['retains_95'] for r in rows]==[False,True]
    return dict(amount=raw,returned_bps=bps,buy_nominal=nominal,buy_minimum=lot,
                price_per_raw_microdollars=int(mark),sale=rows)

def verify():
    if not __debug__:raise RuntimeError('assertions required')
    count=source_check()
    summary=[]
    for raw,fee in ((400000,20000),(400000,30000),(600000,20000)):
        limit=ceiling(raw)
        at_par=required(raw,fee)
        restore=required(raw,fee,floor_ratio=F(1))
        assert restore>limit and (at_par>limit)==(fee==30000)
        assert ceiling(raw,75)<=ceiling(raw,74)<=limit
        for i in range(995,1006):
            rate=F(i,1000)
            assert required(raw,fee,rate)>=at_par
            assert required(raw,fee,rate,F(1))>=restore
        summary.append(dict(amount=raw,fee_per_leg=fee,upper_zero_bps=limit,
                            upper_sale_at_74=ceiling(raw,74),upper_sale_at_75=ceiling(raw,75),
                            needs_95=at_par,needs_restore=restore,minimum_restore_shortfall=restore-limit,
                            needed_low_rate=required(raw,fee,F(995,1000)),needed_high_rate=required(raw,fee,F(1005,1000))))
    assert [r['minimum_restore_shortfall'] for r in summary]==[15640,35640,3460]
    examples=[witness(raw,bps) for raw in (400000,600000) for bps in (74,75)]
    # Fractional arithmetic alone would falsely exclude the coarse lot on the 40-cent ticket.
    for bps in (74,75):
        assert 400000*BAND**2*F(10000-bps,10000)**2 < 420000
    return dict(checked_sources=count,units='microdollars at par except where indicated',
                cases=summary,arithmetic_only=examples,network=0)

if __name__=='__main__':
    import json
    print(json.dumps(verify(),sort_keys=True))
