"""End-to-end synthetic fixture. Temporary files are confined to this review directory."""
from array import array
from contextlib import ExitStack
import csv
from pathlib import Path
import tempfile
from audit import TABLES, Tables, examine, freeze, save
from preflight import digest
from reconstruct import HERE, GROUPS, A, B, C, ensure

class SyntheticTables:
    def __init__(self,stack,directory):
        self.files = {n:stack.enter_context((directory/(n+'.csv')).open('x',encoding='ascii',newline=''))
                      for n in TABLES}
        self.writers={}
    def row(self,n,pred):
        if n not in self.writers:
            self.writers[n]=csv.DictWriter(self.files[n],fieldnames=tuple(pred))
            self.writers[n].writeheader()
        self.writers[n].writerow(pred)

def exercise():
    code=freeze()
    tapes={}
    for group,names in GROUPS.items():
        tapes[group]={}
        for j,sym in enumerate(names):
            p=array('d',[100.+((t+j*41)%200)*.18 for t in range(C)])
            if j==2: p[B+1]=0.
            if j==0: p[A+42]=0.
            tapes[group][sym]=(p,p,p)
    with tempfile.TemporaryDirectory(dir=HERE) as workspace:
        folder=Path(workspace)
        with ExitStack() as stack:
            summary=examine(tapes,SyntheticTables(stack,folder))
        with ExitStack() as stack:
            t=Tables(stack,folder)
            ensure(examine(tapes,t)==summary,'synthetic evaluation changed')
            counts=t.finish()
        ledger=folder/'trades.csv'
        with ledger.open('r',encoding='ascii',newline='') as fp:
            parsed=list(csv.DictReader(fp))
        ensure(parsed,'no synthetic sales')
        parsed[0]['net']=str(int(parsed[0]['net'])+1)
        with ledger.open('w',encoding='ascii',newline='') as fp:
            writer=csv.DictWriter(fp,fieldnames=tuple(parsed[0]))
            writer.writeheader()
            writer.writerows(parsed)
        try:
            with ExitStack() as stack:
                examine(tapes,Tables(stack,folder))
        except ValueError as exc:
            ensure('trades row 1 net' in str(exc),'unexpected failure')
        else:
            raise AssertionError('failed to reject a changed sale')
    print(save('matrix.json',dict(adapter=code,driver=digest(HERE/'matrix.py'),
                                  synthetic=True,one_microdollar_error_rejected=True,**counts)))
    print(counts)

if __name__=='__main__':
    exercise()
