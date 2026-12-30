"""Inspect each prior approval by exact pool identity. No fabrication of missing sales."""
from decimal import Decimal as F
import native as n, four
from capture import TOKEN_2022,blob
from native import ok,S,H,U
def audit():
    n.check_seal()
    tape,provenance,_=four.tapes('dev')
    base=n.read('baseline.json')
    selected=[x for x in base['rows']if x['passed']]
    ok(len(selected)==3,'expected original paper research evidence')
    result=[]
    for item in selected:
        name=item['name'];d=provenance[name]
        ok(item['kind']==2 and not item['ref']and item['quoted']and item['amt']==620000,'scope')
        ok(n.sha(blob([d['mint'],d['pair'],d['quote_mint'],d['dex_id'],TOKEN_2022]))==item['id'],'not this pool')
        t=item['t'];a=(int(t)//S+1)*S
        bars=[tape[name].get(k)for k in range(a,a+H,S)]
        ok(len(bars)==12 and all(bars)and 0<a-t<=S,'complete next hour')
        point=bars[0][0]
        cost=F(item['amt'])/U;resale=F(item['back'])/U
        fee=50000*four.RATE;deposit=(four.TOK+four.WRAP)*four.RATE
        max_return=min(resale,F('.97')*cost)
        basis=cost+fee+deposit
        margin=max_return-fee-F('.85')*basis
        per_case=dict(symbol=name,approved=t,start=a,principal=float(cost),minimum=float(resale),
            fee=float(fee),deposit=float(deposit),total=float(basis),room=float(margin),
            trigger=float((max_return-fee)/basis-1),hurdle=float((basis+fee)/resale-1),
            price_change=[bars[j-1][3]/point-1 for j in (1,3,6,12)],
            low=min(x[2]for x in bars)/point-1,high=max(x[1]for x in bars)/point-1)
        result.append(per_case)
    return result
if __name__=='__main__':
    a=audit();print(n.write('votes-before.json',a))
    for row in a:
        print(n.iso(row['approved']),row['symbol'],'hour',row['price_change'][-1],'peak',row['high'],
              'floor',row['low'],'opening',row['trigger'],'hurdle',row['hurdle'])

