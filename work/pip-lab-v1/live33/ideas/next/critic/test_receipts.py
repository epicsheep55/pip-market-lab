"""Two receipt domains. Fabricated bookings only."""
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import json,runpy,sys

HERE=Path(__file__).resolve().parent
PIN='22fce0433550d555be6c5bbff5e0d6a8659287c896e17dad0249a34c9407796a'
FIX='3e8d07946c7af987351e3b759bd564ba4f7d9d406f168be25fd2a5e2721d2ccc'


def render():
    def source(p,pin):
        assert sha256(p.read_bytes()).hexdigest()==pin
        return runpy.run_path(str(p))
    m=source(HERE.parent/'validated.py',PIN)
    fixture=source(HERE/'attack_calendar.py',FIX)
    log,rows=fixture['fixture']()
    seal=m['seal']
    def receipts(r,s):
        return dict(decisions=seal(r),bookings=seal(s))
    original=receipts(log,rows)
    def export(r,s):
        cash={k:D(8) for k in fixture['ARMS']}
        for a in s:
            cash[a['feed'],a['micro']]+=a['credit']-a['debit']
        return dict(synthetic=True,real_authority=False,fresh_sales=0,withheld=False,at_hour=8736,
                    causes=(),unresolved=(),outstanding=D(0),reviews=r,records=s,retained_cash=cash,
                    result=m['audited_endpoint'](r,s,cash,seal(r)))
    valid=export(log,rows)
    assert not valid['result']['passed'] and m['verify_export'](valid,original)
    loss=fixture['LOSS']
    amended=[dict(r,status='prior_refusal',prior_ok=(False,)*4) if r['d']==loss else r for r in log]
    reduced=[r for r in rows if r['d']!=loss]
    replaced=[dict(r,status='open_refusal',reason='open',exit=None,
              **dict.fromkeys(('units','buy','sell','debit','credit','net'),D(0))) if r['d']==loss else r
              for r in rows]
    matrix={}
    for kind,r,s in [('alter_prior_gate_and_omit',amended,reduced),('substitute_open_refusal',log,replaced)]:
        data=export(r,s)
        assert data['result']['passed']
        v=receipts(r,s)
        outcomes=[]
        for d,b in [(0,0),(1,0),(0,1),(1,1)]:
            pair=dict(decisions=(original,v)[d]['decisions'],bookings=(original,v)[b]['bookings'])
            try:
                ok=m['verify_export'](data,pair)
            except ValueError:
                ok=False
            outcomes.append(ok)
        matrix[kind]=outcomes
    assert matrix['alter_prior_gate_and_omit']==[False,False,False,True]
    assert matrix['substitute_open_refusal']==[False,False,True,True]
    doc=dict(synthetic=True,driver=PIN,source=sha256(Path(__file__).read_bytes()).hexdigest(),
             columns=['both_retained','new_decisions','new_bookings','both_new'],
             accepted_mutations=matrix,
             finding='Retain both original digests. Authenticating the decision calendar alone does not authenticate later opening dispositions.')
    return (json.dumps(doc,separators=(',',':'))+'\n').encode('ascii')


if __name__=='__main__':
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site
    value=render()
    assert value==(HERE/'ReceiptBoundary.json').read_bytes()
    print('Two-receipt boundary verified',sha256(value).hexdigest())
