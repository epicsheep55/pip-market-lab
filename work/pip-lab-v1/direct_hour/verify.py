"""Compare all cells with the independent verifier. No quote requests."""
from pathlib import Path
import sys,runpy
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import release as r
from prices import must,raw_json,encode,ASSETS
from fetch import digest,save
REF=HERE.parent/'teams'/'direct_hour_audit'/'audit.py'
PIN='ce645be4dc5af666b2a1778ed1b71ffd52a18ead2bb3de54edcb74ea7d88e479'
def check_cell(c,ref):
    require=c['observations']
    must(require==ref['paired'])
    must(c['threshold']==(ref['thresholds']['threshold']if require else None))
    for k,total in c['limits'].items():must(total==ref['passes'][k])
    must(c['later_positive_and_initial_checks']==ref['illustrative_later']['positive'])
    for k,name in zip(('both','initial','later','neither'),('both','immediate_only','later_only','neither')):
        must(c['flags'].get(k,0)==ref['transitions'][name])
    for k,name in zip(('initial','later','change'),('initial','later','difference')):
        d=ref['margins'][name]
        must(c[k]==dict(total=d['total'],lowest=d['minimum'],highest=d['maximum'],positive=d['positive'],
                        flat=d['zero'],negative=d['negative'],after_best_positive=d['remaining_total'],remaining=d['remaining']))
def compare(flat,doc):
    must(digest(REF)==PIN)
    independent=runpy.run_path(str(REF))
    must(independent['verify'](flat,doc['per_start'])is True)
    summary=independent['summarize'](flat)
    cells=0
    for key,bins in doc['summary'].items():
        for period,group in bins.items():
            if group is None:continue
            exp=summary['all_ten'if period=='all' and len(flat)==40 else 'first_five'if period=='all' else period]
            known=exp['main']if key=='three'else exp['by_asset'][key]
            must(known['planned']==group['intended'] and known['receipt_codes']==group['tally'])
            must(group['ordered_evidence']==known['authenticated_chain_observations']==0)
            for mode,path in group['paths'].items():
                if key=='WSOL'and mode=='bridge':
                    must(path['n']==0)
                    continue
                ctrl=known['paths'][mode]
                must(ctrl['paired']==path['n'] and set(ctrl['costs'])==set(path['cases']))
                for case,o in path['cases'].items():
                    check_cell(o,ctrl['costs'][case]);cells+=1
    return cells
def test():
    from test import three
    trials=[]
    for size in (5,10):
        data=[]
        for i in range(size):
            for name in ASSETS:
                a,b,c=three(name,'direct'if name=='WSOL'or i%2==0 else 'bridge')
                if i==0:c=None
                if i==1:b=dict(status='stopped')
                if i==3:
                    c['expected']=589000;c['minimum']=589000*9925//10000
                data.append(dict(asset=name,block=i,buy=a,immediate=b,later=c))
        proj=[r.proxy(s)for s in data]
        obj=dict(summary=r.summarize(proj),per_start=proj)
        trials.append(compare(data,obj))
        obj['summary']['JUP']['all']['paths']['direct']['cases']['low_0']['initial']['remaining']+=1
        try:compare(data,obj)
        except ValueError:pass
        else:raise ValueError('accepted changed summary')
    return trials
def main(pin,sha,blocks):
    must(blocks in (5,10))
    f=HERE/('Summary-%02d.json'%blocks)
    must(digest(f)==sha)
    doc=raw_json(f.read_bytes())
    must(doc['pin']==pin and len(doc['inputs'])==2*blocks)
    must(encode(r.build(pin,doc['inputs']))==f.read_bytes())
    flat=r.pairs(r.previous(pin,doc['inputs']))
    checked=compare(flat,doc)
    record=dict(source=sha,method=pin,validator=PIN,script=digest(Path(__file__)),count=len(flat),summary_profiles_checked=checked,
                controls=test())
    p=HERE/('Verified-%02d.json'%blocks)
    if not p.exists():save(p,record)
    must(p.read_bytes()==encode(record))
    print('verified',checked,digest(p))
if __name__=='__main__':
    must(sys.version_info[:2]==(3,12)and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site)
    if len(sys.argv)==1:print('controls',test())
    else:main(sys.argv[1],sys.argv[2],int(sys.argv[3]))
