"""Preserve the first hold independently of the other funded replays."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import replay as first
from market import *
from engine import *
from stats import month_rows,cuts,risk,contributions,limits

ORIGINAL='302e32a5723dd5df25f638b279efb3d8e96347a5f3ce62b5c26a66f3295fd0f6'
OTHER='c60afdb1f4dd27c1f09fbaa01e43cd9053a6c08282ffa25cd57ee90bbb61713c'
NAMES2=('liquid','matched','all','mid','hold','drop','skip','low','pay')

def verify_original():
    b=load_blob(ROOT/'Blocked.json')
    require(digest(b)==ORIGINAL and digest(load_blob(ROOT/'independent'/'Blocked.json'))==OTHER,'original stop')
    f=json.loads(b)
    first.verify(f['lead'],f['other'])
    require(digest(load_blob(ROOT/'Started.json'))==
            'c34ba4706393ddcd708fd1109b543603d981ced6347417777999246b16002df2','first marker')
    return f

def sealpins():
    return {n:digest(load_blob(ROOT/n))for n in
            ('Completion.md','completion.py','Blocked.json','Started.json','Seal.json','independent/Blocked.json')}

def check_gate(books,stages,k):
    def result(condition):
        return 'true'if condition else 'false'
    def hit(s):
        return ('unknown' if k+s not in stages else result(all(t['gap']>=0 for t in stages[k+s])))
    def outcome(fields):
        return min(fields,key=lambda a:('false','unknown','true').index(a))
    a=books.get(k+'liquid')
    p=books.get(k+'pay')
    tests={'sales':result(a.summary.ordinary>=100)if a else 'unknown','positive':result(a.accum>0)if a else 'unknown'}
    for n in ['matched','all','hold']:
        other=books.get(k+n)
        tests[n]=result(a.accum>other.accum)if a and other else 'unknown'
    for n in ['liquid','skip','drop','low']:
        tests['goal_'+n]=hit(n)
    tests['research']=outcome(tests.values())
    tests['full_pay']=result(all(t['paid_full']==t['months']for t in stages[k+'pay'])and p.funds>=START)if p else 'unknown'
    tests['income']=outcome([tests['research'],tests['full_pay']])
    return dict(case=k+'liquid',**tests)

def compute(tape,minimum):
    weekly_obs={};ranges=[];medians=[]
    for k,(start,stop) in WINDOWS.items():
        for d in weekly(start,stop):
            ob=record(tape,d)
            weekly_obs[d]=ob
            ranges.append(limits(d,k,ob))
            for n in NAMES:
                r=ob.ratio[n]
                medians.append(dict(window=k,day=d,name=n,lower_2=ob.lower[n],upper_2=ob.upper[n],
                                    midpoint_4=ob.mid4[n],relative_n=r.numerator,relative_d=r.denominator))
    statements=[];books={};stages={};months=[]
    blocked={};events=[];assess=[]
    for k in WINDOWS:
        for bp in (20,50):
            key=k+'/'+str(bp)+'/'
            for m in NAMES2:
                name=key+m
                state=dict(case=name,state='complete',day='',name='',reason='')
                statements.append(state)
                if m in ('drop','skip'):
                    if key+'liquid'not in books:
                        state['state']='dependent'
                        continue
                    remove,miss=removals(books[key+'liquid'])
                path=Book(name,tape,minimum,weekly_obs,remove if m=='drop'else '',miss if m=='skip'else '')
                try:
                    path.run()
                except Blocked as exc:
                    who,d,n,fault=exc.spec
                    require(who==name and path.days[-1].day==d-DAY,'partial calendar')
                    state.update(state='blocked',day=d.isoformat(),name=n,reason=fault)
                    blocked[name]=path
                    lot=path.lots[n]
                    row=tape[n][d]
                    reason=('gap'if m!='hold'and lot.bought!=d and row.o*100<=lot.entry*85 else
                            'rotate'if m!='hold'and path.schedule and path.schedule[-1].day==d and
                            path.schedule[-1].target!='-'and n not in path.schedule[-1].target.split()else
                            'stop'if m!='hold'and row.l*100<=lot.entry*85 else 'final')
                    quote=dict(gap=row.o,rotate=row.o,stop=row.l if m=='low'else None,final=row.c)[reason]
                    prev=tape[n][d-2*DAY]
                    gross,_=sale(lot,bp,quote)
                    prior=lot.principal if lot.bought==d else 0
                    require(approved(gross,n,prev,minimum,prior)==fault,'unconfirmed denial')
                    events.append(dict(case=who,day=d,name=n,reason=reason,blocked=fault,
                        bought=lot.bought,debit=lot.debit,gross=gross,prior=prior,
                        cap=prev.floor*DOLLAR//(100*SCALE*SCALE),
                        max_cap=prev.ceiling*DOLLAR//(100*SCALE*SCALE),
                        held=' '.join(sorted(path.lots)),settled_before=path.days[-1].settled))
                    continue
                books[name]=path
                ledger=month_rows(path)
                months.extend(ledger)
                stages[name]=list(cuts(ledger))
            assess.append(check_gate(books,stages,key))
    f=verify_original()
    e=events[0]
    require([e['case'],str(e['day']),e['name'],e['blocked']]==f['error'],'first denial')
    out={'Summary.csv':first.table(Summary._fields,[b.summary for b in books.values()]),
         'Monthly.csv':first.objects(months),'Checkpoints.csv':first.objects([x for a in stages.values()for x in a]),
         'Risk.csv':first.objects([risk(b)for b in books.values()]),
         'Assets.csv':first.objects([a for b in books.values()for a in contributions(b)]),
         'Decision.csv':first.objects(assess),'Bounds.csv':first.objects(ranges),'Inputs.csv':first.objects(medians),
         'Status.csv':first.objects(statements),'Blocks.csv':first.objects(events)}
    for file,cls,prop in [('Daily.csv',Daily,'days'),('Sales.csv',Sale,'sales'),
                          ('Weekly.csv',Weekly,'schedule'),('Denials.csv',Denied,'denied')]:
        out[file]=first.table(cls._fields,[item for book in books.values()for item in getattr(book,prop)])
        out['Partial'+file]=first.table(cls._fields,[item for book in blocked.values()
            for item in getattr(book,prop)if (item.sold if prop=='sales'else item.day)<book.day])
    require(len(statements)==36 and set(blocked).isdisjoint(books),'cases')
    return out

def run(save,pin,replica_path,replica_pin):
    verify_original()
    h=load_blob(ROOT/'CompletionSeal.json')
    require(digest(h)==pin and json.loads(h)['inputs']==sealpins(),'supplement pin')
    require('/'not in replica_path and '\\'not in replica_path and replica_path.endswith('.json'),'replica seal name')
    require(digest(load_blob(ROOT/'independent'/replica_path))==replica_pin,'reviewer pin')
    s=dict(seal=pin,replica=replica_path,replica_pin=replica_pin)
    if save:print('Marker.json',first.emit('Marker.json',first.enc(dict(**s,utc=first.now()))))
    marker=json.loads(load_blob(ROOT/'Marker.json'))
    require({a:marker[a]for a in s}==s,'marker change')
    out=compute(*read())
    require(json.loads(h)['inputs']==sealpins(),'modified')
    s.update(marker=marker['utc'],files={f:first.emit(f,b,save)for f,b in out.items()})
    print('Receipt.json',first.emit('Receipt.json',first.enc(s),save))
    print(out['Decision.csv'].decode('ascii').rstrip())

if __name__=='__main__':
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and
            sys.version_info[:2]==(3,12) and __debug__,'isolated 3.12')
    if sys.argv[1:]==['seal']:
        verify_original()
        print('CompletionSeal.json',first.emit('CompletionSeal.json',first.enc(dict(inputs=sealpins(),utc=first.now()))))
    elif len(sys.argv)==5 and sys.argv[1]in ('score','check'):
        run(sys.argv[1]=='score',*sys.argv[2:])
    else:raise SystemExit('seal or score/check with lead pin, independent seal name and pin')
