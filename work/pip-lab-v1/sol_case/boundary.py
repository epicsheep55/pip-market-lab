"""Additional fixed boundary challenges after closed PIP-120 replay."""
import sys,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import run as r
from run import check,c
def main():
    record=json.loads((HERE/'Replay.json').read_bytes())
    for k,v in record['code'].items():check(c.ident(HERE/k)==v)
    check(r.test())
    mark=6000000000
    L=r.amount(400000,mark,50)
    results=[]
    for f,x,open19,flag,price,net in [(21000,5184126000,mark,1,5184126000,-60189),
                                     (21000,5184127000,mark,0,mark,-6511),
                                     (21000,5184126000,5000000000,1,5000000000,-72302),
                                     (21000,5210000000,mark,0,mark,-6511),
                                     (50000,5210000000,mark,1,5210000000,None)]:
        data=[(mark,mark,mark,mark,2,1)]*20
        data[18]=(mark,mark,x,mark,2,1)
        data[19]=(open19,open19,open19,open19,2,1)
        when,stopped,exit_price=r.closing(data,6,20,L,400000,mark,f,50)
        check((when,stopped,exit_price)==(19,flag,price))
        outcome=r.receive(L,exit_price,50)-400000-r.cost(f,mark)-r.cost(f,exit_price)
        if net is not None:check(outcome==net)
        results.append([f,x,open19,stopped,exit_price,outcome])
    for P,cap in r.BALANCES.values():
        check(not c.eligible(cap,P,8000000,10000000,7920792100))
    check(c.eligible(800000,400000,6430000,10000000,mark))
    check(not c.eligible(800000,400000,6429999,10000000,mark))
    check(c.eligible(800000,400000,6430003,10000000,6000005000))
    check(not c.eligible(800000,400000,6430002,10000000,6000005000))
    print('matched',c.put('Challenges.json',dict(frozen=c.ident(HERE/'Replay.json'),boundary=c.ident(HERE/'boundary.py'),admissions=6,stops=results,existing_controls=True)))
if __name__=='__main__':main()
