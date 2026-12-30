"""Expected synthetic cross-team challenge values."""
from repeats_exact import HOME,Pick,resolve,summarize,verify_protocol,Q
import json
BOOK={
 7:'A:0 B0 .',8:'A0 B0 .',9:'A-1 B0 C1',10:'A? B1 .',11:'A0 . .',12:'. . .',
 13:'B0 C0 .',14:'C0 B0 .',15:'X',16:'A0 B0 .',17:'A0 B0 .',18:'A1 D-2 E0.5'}
def decode(s):
    if s=='.':return None
    code=s[0]
    q='USDC' if s.startswith('A:')else'USDT'
    p=s[2:] if q=='USDC' else s[1:]
    return Pick(code,q,None if p=='?' else Q(p))
def vector():
    records={n:(tuple(map(decode,s.split()))+(None,)*6 if s!='X' else False) for n,s in BOOK.items()}
    priced,status,switch=resolve(records,18)
    return dict(status=status,switch=switch,per_start=[e.metrics() for e in priced],summary=summarize(priced))

if __name__=='__main__':
    verify_protocol()
    result=vector()
    out=(json.dumps(result,default=str,indent=2)+'\n').encode()
    p=HOME/'cooldown-common.json'
    if p.exists():assert out==p.read_bytes()
    else:
        with p.open('xb')as f:f.write(out)
    print(result['summary'])
