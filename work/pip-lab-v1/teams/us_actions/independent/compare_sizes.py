"""Compare all 24 entry rows, independent of formatting."""
from pathlib import Path
import sys,csv,io
from fractions import Fraction as Q
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from market_source import safe,digest,encode,write_or_check,check,runtime
PINS={'SnapshotReview.json':'d1935c5952dea1d1e2c3599d04876145a7286b702ef550fe991c366687d04762',
      'SnapshotSizes.csv':'343ade654115a176be6b00c157cdd488a164048814312b5cde0300452e9215e6',
      '../Sizing.md':'30ae585fe2487c1f5f04657447911e3f076ff9543ccfbd84173fd2f6e1f79514',
      '../EntryOnly.csv':'fe8a2b47c57f3115587a2a42504f2d0da2e66e7ec28ef7aa56a4a79807385c82',
      '../sizing.py':'29f8d9e401af07c88d4189bde0613cf455d0bb9efd44651cad649dacc968f26d'}
def read(raw,reviewer):
    rows=csv.reader(io.StringIO(raw.decode('ascii')),strict=True)
    cols='date,symbol,published,raw_price,bp,budget,units,debit,residual,one_more_total' if reviewer else 'day,symbol,price,bp,budget,shares,cost,residual,next_total,one_share'
    check(next(rows)==cols.split(','),'fields')
    table={}
    for row in rows:
        check(len(row)==10,'size')
        vals=list(map(Q,row[3 if reviewer else 2:]))
        p,bp,cap,n,spent,left,more=vals[:7]
        x=(row[0],row[1],bp,cap)
        check(x not in table,'key')
        one=more if n==0 else more-spent+1
        check(one==1+p*(1+bp/10000),'one share')
        table[x]=(p,n,spent,left,more,one if reviewer else vals[-1])
    check(len(table)==24,'coverage')
    return table
def main():
    runtime()
    files={k:safe((HERE/k).resolve())for k in PINS}
    check({k:digest(v)for k,v in files.items()}==PINS,'pins')
    lhs=read(files['../EntryOnly.csv'],False)
    rhs=read(files['SnapshotSizes.csv'],True)
    errors=[str(k) for k in set(lhs)|set(rhs) if lhs.get(k)!=rhs.get(k)]
    obj=dict(pins=PINS,script=digest(safe(Path(__file__))),entry_rows=24,keys_per_row=4,numeric_fields_per_row_excluding_keys=6,
             checked_fields_including_keys=240,disagreements=sorted(errors),portfolio_profit=None,proved_orders=0)
    print(write_or_check('SizingMismatch.json'if errors else 'SizeMatch.json',encode(obj)))
    check(not errors,'disagreement')
if __name__=='__main__':main()
