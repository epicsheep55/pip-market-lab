"""PIP-185. Receipt-bound calendar screen followed by an explicit priced stage."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import archive as a
import ledger

FILES=('Plan.md','Schema.md','archive.py','ledger.py','run.py','tests.py',
       'critic/witness.py','critic/Initial.txt','critic/witness2.py','critic/Proof-2.json','critic/Critique.md')


def method():
    return dict(proposal='PIP-150',study='PIP-185',inputs=a.sources(),
                sources={name:a.digest((a.HERE/name).read_bytes()) for name in FILES})


def check(frozen):
    seal=a.json.loads(a.authenticated(a.HERE/'Seal.json',frozen))
    a.must(seal['method']==method(),'version mismatch')
    return seal['method']['inputs']


def screen(frozen):
    inputs=check(frozen)
    records=a.histories(inputs)
    screen={}
    anchors={}
    for name,reference in a.REF.items():
        tapes=a.Market(inputs,name)
        labels=a.references(tapes)
        anchors[name]=dict(reference=reference,days=list(labels.values()))
        for key,book in records.items():
            if book['group']==name:
                screen[key]=a.screen(tapes,book,labels)
        del tapes
    a.must(len(screen)==48,'screen matrix')
    check(frozen)
    summary=dict(seal=frozen,screen=a.record('Screen.json',screen),anchors=a.record('Anchors.json',anchors))
    later={k:v['rise_closed'] for k,v in screen.items() if k.endswith('|later')}
    summary.update(later_possible=later,later_100=sum(v>=100 for v in later.values()))
    receipt=a.record('Calendar.json',summary)
    print('Calendar',receipt,'Screen',summary['screen'],'Anchors',summary['anchors'])
    print('Possible 100 later',summary['later_100'],'highest',max(later.values()))


def price(frozen,calendar):
    inputs=check(frozen)
    prescreen=a.json.loads(a.authenticated(a.HERE/'Calendar.json',calendar))
    a.must(prescreen['seal']==frozen,'calendar method')
    screen=a.json.loads(a.authenticated(a.HERE/'Screen.json',prescreen['screen']))
    anchors=a.json.loads(a.authenticated(a.HERE/'Anchors.json',prescreen['anchors']))
    records=a.histories(inputs)
    paths={}
    for group in a.REF:
        market=a.Market(inputs,group,False)
        a.must(anchors[group]['days']==list(a.references(market).values()),'daily reference')
        for k,record in records.items():
            if record['group']==group:
                paths[k]=ledger.compare(market,record,screen[k])
        del market
    a.must(set(paths)==set(screen)==set(records),'full coverage')
    checks=ledger.check_all(screen,paths)
    check(frozen)
    proof=dict(frozen=frozen,calendar=calendar,paths=a.record('Results.json',paths),
               controls=a.record('Checks.json',checks))
    pin=a.record('Receipt.json',proof)
    print('Receipt',pin,'Results',proof['paths'],'Checks',proof['controls'])


if __name__=='__main__':
    a.environment()
    if len(sys.argv)==3 and sys.argv[1]=='screen':
        screen(sys.argv[2])
    elif len(sys.argv)==4 and sys.argv[1]=='price':
        price(*sys.argv[2:])
    else:
        raise ValueError('screen SEAL or price SEAL CALENDAR')
