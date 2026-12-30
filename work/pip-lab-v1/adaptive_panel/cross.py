"""Reconcile explicit dollar ledgers, including future-time checks and current decisions."""
from pathlib import Path
from decimal import Decimal as D
import json,csv,hashlib,sys
F=Path(__file__).resolve().parent
C=F.parent/'teams/adaptive_panel_review'
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def table(p,name):
    with (p/(name+'.csv')).open(encoding='ascii',newline='')as buf:
        return list(csv.DictReader(buf))
def align(r,n):
    if n!='Choices':return r
    out={}
    for k,v in r.items():
        if k in ('leader','two','exclude'):out[k]=v.replace('|','+')or 'cash'
        elif k in ('first_session','month','start','end','known_at'):
            out[dict(start='from_month',end='to_month',known_at='decision_day').get(k,k)]=v
        else:out[k+'_cents']=str(int(D(v)*100))
    return out
def main():
    assert h(F/'Result.json')=='70fab74d4118720a2069288be9c42ea3b1a6db3fba3311e2d5296628be892681'
    assert h(C/'Evidence.json')=='3e244e2caff8b019d6fddc5ea068adc1180a556ededb2ff6d52d837c2e21e6a3'
    report=dict(result=h(F/'Result.json'),reference=h(C/'Evidence.json'),matched={},mismatches=0,examples=[],maximum={},fields=0)
    def index(rows,keys):
        d={tuple(r[k]for k in keys):r for r in rows}
        assert len(d)==len(rows)
        return d
    for n,idx in [('Accounts','strategy cost mode'),('Late','strategy cost mode'),('Starts','strategy cost mode start'),('Months','strategy cost mode month'),('Choices','month'),('Weights','strategy month symbol')]:
        title=n+'.csv'
        assert h(F/title)==json.loads((F/'Result.json').read_bytes())['digests'][title]
        assert h(C/title)==json.loads((C/'Evidence.json').read_bytes())['files'][title]['sha256']
        a=index(table(F,n),idx.split());b=index([align(x,n)for x in table(C,n)],idx.split())
        assert a.keys()==b.keys(),(title,len(a),len(b),list(a.keys()-b.keys())[:1],list(b.keys()-a.keys())[:1])
        for key,row in a.items():
            other=b[key]
            assert row.keys()==other.keys(),(title,row.keys(),other.keys())
            for k,x in row.items():
                y=other[k]
                report['fields']+=1
                if x==y:continue
                try:
                    gap=abs(D(x)-D(y))
                    col='fraction' if k in ('drawdown','weight') else 'dollars'
                    report['maximum'][col]=max(float(gap),report['maximum'].get(col,0))
                    budget=D('1e-10')if col=='fraction'else D('1e-6')
                    if gap<=budget:continue
                except ArithmeticError:pass
                report['mismatches']+=1
                if len(report['examples'])<5:report['examples'].append((n,key,k,x,y))
        report['matched'][n]=len(a)
    print(report)
    assert not report['mismatches']
    new=(json.dumps(report,sort_keys=True,indent=1)+'\n').encode('ascii')
    out=F/'Agreement.json'
    if not out.exists():
        with out.open('xb')as w:w.write(new)
    assert out.read_bytes()==new
    print(h(out))
if __name__=='__main__':
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode
    main()
