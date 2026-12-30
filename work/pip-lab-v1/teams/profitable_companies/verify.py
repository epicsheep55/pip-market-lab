"""Offline receipt and reconciliation checks, standard library only."""
import json
from pathlib import Path
import subprocess
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from model import HERE, sha, now, dump

def load(path):
    return json.loads((HERE/path).read_bytes())

def run(program,*args):
    subprocess.run([sys.executable,'-B','-I','-S',str(HERE/program),*args],check=True,cwd=HERE)

def verify():
    assert __debug__ and sys.version_info[:2]==(3,12)
    for name in ['Protocol.json','Code.json','Evidence.json','breadth/Protocol.json','breadth/Code.json',
                 'breadth/Evidence.json','ChecksSeal.json']:
        for file,digest in load(name)['files'].items():
            assert sha(HERE/file)==digest,file
    assert load('Protocol.json')['utc'] < load('Attempt.json')['utc'] < load('Source.json')['end_utc']
    assert load('Source.json')['end_utc'] < load('Code.json')['utc'] < load('Evidence.json')['utc']
    assert load('Evidence.json')['utc'] < load('breadth/Protocol.json')['utc'] < load('breadth/Code.json')['utc'] < load('breadth/Evidence.json')['utc']
    assert load('ChecksSeal.json')['utc'] < load('Checks.json')['verified']
    run('test_model.py')
    run('breadth/run.py')
    run('independent/test_bounds.py')
    for sub in ['rebuild','gains','breadth','counts']:
        run('independent/'+sub+'.py','check')
    run('independent/compare.py')
    total=load('independent/Comparison.json')['total']
    assert total==1714
    lead=load('breadth/Result.json')
    other=load('independent/Breadth.json')
    assert lead.keys()==other.keys()
    breadth_checks=0
    maxdiff=0
    for key,results in other.items():
        for k,value in results.items():
            diff=abs(lead[key][k]-value)
            assert diff<=(1e-5 if k in ('median','matched') else 0)
            breadth_checks+=1
            maxdiff=max(maxdiff,diff)
    assert breadth_checks==28
    obs=load('Coverage.json')
    check=load('independent/Counts.json')
    count_checks=0
    for region in ['firms','firms_jan2016_june2026']:
        for group,row in obs[region].items():
            for metric,x in row.items():
                assert check[f'{region}/both/{group}'][metric]==x
                count_checks+=1
    assert count_checks==40
    for k,row in load('Spending.json').items():
        assert row['full']>=row['retained']>=row['joint']>=0
        assert row['full']>=row['unimpaired'] and row['full']>=row['floor']>=row['joint']
        assert row['full']==row['retained']+row['spent_savings']
        assert row['capacity']<=row['spend_capacity']
        if k.startswith('120/60/') and k.split('/')[3] in ['mix','value']:
            _,_,era,group,cost=k.split('/')
            name='narrow' if group=='value' else group
            cross=lead[era+'/'+cost]['crossover'][name+'/'+name]
            for metric,x in cross.items():
                assert abs(x-row[metric])<1e-5,(k,metric)
    timing=load('Checks.json')['result']['adjacent_launches']
    ref=load('Holding.json')
    for h,values in timing.items():
        assert abs(values['early_continued']-ref['12/all/value/base']['minimum']*ref[h+'/all/value/base']['maximum']/(40000*.998/1.002))<1e-5
    return dict(primary_fields=total,additional_breadth_fields=breadth_checks,additional_summary_counts=count_checks,
                max_breadth_usd_discrepancy=maxdiff,lead_extra_accounting_checks=load('Checks.json')['result']['n'])

if __name__=='__main__':
    obj=verify()
    if sys.argv[1:]==['--write']:
        dump('Agreement.json',dict(utc=now(),result=obj))
    else:
        assert obj==load('Agreement.json')['result']
        assert load('Disposal.json')['deleted'] and not (HERE/'.private/source.zip').exists()
        if (HERE/'Release.json').exists():
            release=load('Release.json')
            for f,digest in release['files'].items():
                assert sha(HERE/f)==digest,f
    print('Reconciliation complete',obj)
