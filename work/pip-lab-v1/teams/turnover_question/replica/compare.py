"""Only after independent results are locked, compare published path subset against first-principles reconstruction."""
from compute import *
from copy import deepcopy

def compare(paths,observed):
    equal(sorted(observed),sorted(paths),'path inventory')
    nfields=nsales=0
    for name,path in paths.items():
        data=observed[name]
        for k,v in path.items():
            must_key=k in data
            need(must_key,(name,'missing field',k))
            actual=data[k]
            if encode(actual)!=encode(v):
                if k=='trades':
                    equal(len(actual),len(v),(name,'number of trades'))
                    for j,(s,t) in enumerate(zip(actual,v)):
                        equal(encode(s),encode(t),(name,'trade',j))
                equal(encode(actual),encode(v),(name,k))
            nfields+=1
        nsales+=len(path['trades'])
    return dict(accounts=len(paths),sales=nsales,fields=nfields,all_match=True)

def challenge(paths):
    done=[]
    def reject(label,path,key,replacement):
        altered=deepcopy(paths)
        altered[path][key]=replacement
        try:compare(paths,altered)
        except AssertionError:done.append(label)
        else:raise AssertionError(label)
    one='majors/validation/standard/challenge'
    first=paths[one]
    reject('one microdollar',one,'closed_net',first['closed_net']+1)
    reject('veto count',one,'vetoes',first['vetoes']+1)
    reject('same settled trade twice',one,'trades',first['trades']+[first['trades'][-1]])
    reject('incorrect gross',one,'gross',first['gross']+1)
    reject('incorrect fees',one,'fees',first['fees']-1)
    reject('stress swapped',one,'scenario','stress')
    reject('missing sale as zero','solana/later/standard/base','net',0)
    reject('gap dropped','solana/later/standard/base','unresolved',None)
    return done

def run(file,seal,record):
    need(Path(file).name==file and file.endswith('.json'),'result file')
    verified=require_seal()
    ref=json.loads(read(HERE/'Independent.json'))
    equal(verified,ref['freeze'],'independent lock')
    for name,h in ref['files'].items():
        equal(digest(read(HERE/name)),h,'independent '+name)
    paths=json.loads(read(HERE/'Paths.json'))['paths']
    report=read(HERE.parent/file)
    equal(digest(report),seal,'published result')
    other=json.loads(report)['paths']
    value=compare(paths,other)
    value.update(independent=digest(read(HERE/'Independent.json')),source=file,lead=seal,
                 comparator=digest(read(HERE/'compare.py')),mutations_rejected=challenge(paths),
                 columns=sorted(next(iter(paths.values()))),eligible_for_execution=False)
    equal(digest(read(HERE.parent/file)),seal,'stable result')
    print(publish('Comparison.json',encode(value),record),value)
if __name__=='__main__':
    mode,file,seal=sys.argv[1:]
    need(mode in ('record','verify'),'comparison mode')
    run(file,seal,mode=='record')

