"""Fixed direct venue failure labels. Discard individual observations and unrecognized text."""
from pathlib import Path
import json,sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import split as d
PIN='c1d8e88a9f720f74f808d4c61d7855f523bc221b286ec805f31e6e9fdbcd0b0a'
def main(i,key):
    verify=d.day.confirmed(HERE/'Design.json',PIN)
    d.check(d.method()==verify['design']and 0<=i<5)
    grouping=d.day.confirmed(HERE/('Split-%d.json'%i),key)
    d.check(grouping['pin']==PIN and grouping['index']==i)
    data=d.day.confirmed(HERE.parent/'visits'/('window-%d.json'%i),grouping['source'])
    r=d.day.gate.visits()
    assets=d.base.constants()
    parse=r.parse
    def checked(raw):
        v=d.base.prices.decorate(raw,lambda q:d.base.lot.item(parse,q),assets)
        e=raw['evidence']
        v['different']=(e.get('migration_verified')is False
                        and e.get('migration_status')=='not the canonical migration pool'
                        and 'MIGRATION'not in v['yes'])
        return v
    r.parse=checked
    a,b=r.INTERVALS[i]
    rows,bad=r.source(a,b)
    d.check(r.aggregate(rows,bad.copy(),a,b)==data['summary'])
    q,_=d.base.lot.prepare(r,rows,bad,a,b)
    seq=[v for vs in q.values()for v in vs if d.select(v)=='direct']
    stats=d.count(r,seq)
    d.check(stats==grouping['groups']['direct'])
    fields=dict(different=sum(v['different']for v in seq),verified=stats['migration'],
                only_size=sum(v['yes']=={'POSITION_SIZER'} for v in seq),rows=len(seq))
    d.day.fixed_only(fields)
    h=d.save('Reason-%d.json'%i,dict(index=i,split=key,counts=fields,reader=d.day.sha(d.day.blob(HERE/'cause.py'))))
    print('reason',i,h,fields)
if __name__=='__main__':main(int(sys.argv[1]),sys.argv[2])
