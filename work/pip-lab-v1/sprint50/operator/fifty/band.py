"""Point-in-time units for the one retained 50-cent research quote only."""
from pathlib import Path
from decimal import Decimal as D,localcontext,ROUND_CEILING,ROUND_FLOOR
import sys,json,hashlib
BASE=Path(__file__).resolve().parent
def derive():
    path=BASE/'one/Observations.json'
    raw=path.read_bytes()
    assert hashlib.sha256(raw).hexdigest()=='09934bbca71571486542752bf166bf14dd208a08b7b4f9242036c2dc28894595'
    rec=json.loads(raw)
    assert rec['halt']=='partial_sources' and len(rec['cycle']['rows'])==3
    assert len(rec['requests'])==2 and rec['requests'][0]['kind']=='price'
    quotes=[r for r in rec['requests'] if r['kind']=='entry']
    assert len(quotes)==1 and quotes[0]['slot']==3 and quotes[0]['status']==200
    x=rec['details'][2]
    inp,proposal,minimum=x['amounts']['entry']
    assert inp==quotes[0]['amount']==500000 and x['entry_bps']==74 and x['decimals']==6
    assert rec['cycle']['rows'][2]['attempt']['reason']=='price_band'
    assert x['impact_unit']=='unsigned percentage points'
    with localcontext() as c:
        c.prec=80
        usd,spot=D(x['usdc_usd']),D(x['price'])
        gross=D(inp)*usd/1_000_000
        expected=gross/spot
        req=expected*D('.97')
        tokens=D(proposal)/10**x['decimals']
        least=D(minimum)/10**x['decimals']
        age1=(D(x['handshakes']['entry_done'][0])-x['handshakes']['entry'][0])/1_000_000
        age2=(D(x['handshakes']['entry_done'][1])-x['handshakes']['entry'][1])/1_000_000
        assert 0<=D(x['impact']['entry'])<=1 and least<tokens<req
        floor=int((req*10**x['decimals']).to_integral_value(rounding=ROUND_CEILING))
        assert minimum<proposal<floor
        def fmt(n,dec=6):return format(n,'.%df'%dec)
        return dict(usd_input=fmt(gross,10),coin_usd=str(spot),one_usdc=str(usd),expected=fmt(expected),
                    needed_raw=floor,needed=fmt(D(floor)/10**x['decimals']),offered=fmt(tokens),minimum=fmt(least),
                    missing_raw=floor-minimum,offer_short_pct=fmt((1-tokens/expected)*100,5),
                    minimum_short_pct=fmt((1-least/expected)*100,5),
                    implied_coin_usd=fmt(gross/tokens,10),settled=None,orders=0,exit_seen=False,impact_pct=x['impact']['entry'],
                    response_upper_ms=fmt(max(age1,age2),2),fee_effect=None,safety_credit=False)
if __name__=='__main__':
    assert sys.flags.isolated and sys.flags.no_site and __debug__ and sys.flags.dont_write_bytecode and sys.version_info[:2]==(3,12)
    d=derive()
    data=(json.dumps(d,sort_keys=True,ensure_ascii=True,indent=1)+'\n').encode('ascii')
    p=BASE/'Band.json'
    action=sys.argv[1:]
    assert action in (['save'],['check'])
    if action==['save']:
        with p.open('xb') as f:f.write(data)
    assert p.read_bytes()==data
    print(json.dumps(d))
