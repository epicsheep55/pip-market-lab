"""PIP-299. Count-only reconciliation of the last validation stage, no network."""
import collections, json, sys
from pathlib import Path
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
import diagnostic as d
from diagnostic import require, pin
SEAL='3f90f234462ce3cbde85b4eaff158c96892f91e6915e4c53143307d09d0f5eb2'
OBSERVED=set(d.watch.values())|{'other'}

def offline(event,args):
    if event.startswith(('socket.', 'subprocess.', 'os.system')):
        raise ValueError('offline')
sys.addaudithook(offline)

def check(stage,proof,code,n):
    require(set(stage)=={'clock','seal','available','stages','format_count','original'},'schema')
    require(stage['clock']==code and stage['seal']==SEAL and stage['original']==proof,'proof')
    require(type(stage['format_count']) is int and stage['format_count']==n,'count')
    require(type(stage['available']) is bool,'availability')
    a=stage['stages']
    if stage['available']:
        require(type(a) is dict and set(a)<=OBSERVED and all(type(q)is int and q>0 for q in a.values())
             and sum(a.values())==n,'stage totals')
    else:
        require(a is None,'withheld')
    return a

def fixtures():
    base=dict(clock='0315',original='f'*64,seal=SEAL,available=True,format_count=2,stages=dict(other=1,leg_fields=1))
    def run(change):
        return check(base|change,'f'*64,'0315',2)
    for change in [dict(clock='0415'),dict(seal='b'*64),dict(original='0'*64),dict(available=False),
       dict(format_count=3),dict(extra=''),dict(stages=dict(other=-1,leg_fields=3)),
       dict(stages=dict(foreign=2)),dict(stages=dict(other=True,leg_fields=1)),dict(stages={})]:
        try:
            run(change)
        except ValueError:
            continue
        raise AssertionError('bad fixture passed')
    require(run({})==base['stages'] and run(dict(stages=None,available=False)) is None,'good fixtures')
    print('10 malformed records stopped, two valid cases accepted')

def outcome(final):
    require(pin(D/'Check.json')==SEAL and json.loads((D/'Check.json').read_bytes())['pinned']==d.fingerprint(),'method')
    sys.path.insert(0,str(d.O))
    import read_window
    _,hashes,head,states,halt=read_window.history('route')
    require(not final or ('pending' not in states and (halt or read_window.time.time()>=read_window.at('2115')+240)),'time')
    aggregate=collections.Counter()
    records=[]
    for i,(proof,status) in enumerate(zip(hashes,states,strict=True)):
        code=read_window.CODES['route'][i]
        f=D/('Stages-'+code+'.json')
        if proof=='missing':
            require(not f.exists(),'unlinked count')
            continue
        parent=json.loads((d.R/('Visit-%02d.json'%i)).read_bytes())
        require(parent['index']==i,'index')
        n=sum(q['status']=='shape' and 'sent' in q for q in parent['quotes'].values())
        entry=dict(clock=code,source=proof,total=n,observer=None,labeled=None)
        if f.exists():
            require(i>=2,'unexpected')
            stage=json.loads(f.read_bytes())
            a=check(stage,proof,code,n)
            entry['observer']=pin(f)
            if a is not None:
                aggregate.update(a)
                entry['labeled']=sum(a.values())
        records.append(entry)

    counts=dict(visits=len(records),used=sum(r['observer'] is not None for r in records),halt=halt,
        available=sum(r['labeled'] is not None for r in records),seen=sum(r['total'] for r in records),
        labeled=sum(aggregate.values()),categories=dict(aggregate))
    if final:
        output=dict(counts=counts,ledger=records,observer=SEAL,source=head,code=pin(Path(__file__).resolve()))
        f=D/'Aggregate.json'
        if not f.exists():
            d.save(f,output)
        require(json.loads(f.read_bytes())==output,'revision')
        print(pin(f))
    print(counts)

if __name__=='__main__':
    require(__debug__ and sys.version_info[:2]==(3,12) and sys.flags.dont_write_bytecode and sys.flags.no_site and
        sys.flags.isolated and len(sys.argv)==2 and sys.argv[1] in ('check','preview','final'),'check, preview or final')
    fixtures()
    if sys.argv[1]!='check':
        outcome(sys.argv[1]=='final')
