"""Compare independently computed statistics. Re-runnable offline with no private archive."""
from pathlib import Path
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from engine import HERE,load_json,sha
from study import check_code

def audit():
    check_code()
    evidence=load_json('Evidence.json')
    assert sha((HERE/'Summary.json').read_bytes())==evidence['summary_sha256']
    assert sha((HERE/'Code.json').read_bytes())==evidence['sealed_code_sha256']
    reviewer=load_json('independent/Rebuilt.json')
    seal=reviewer['seal']
    assert seal['plan']==load_json('Protocol.json')['plan_sha256']
    assert seal['source']==evidence['source_sha256']
    assert all(sha((HERE/'independent'/name).read_bytes())==v for name,v in seal['files'].items())
    a=load_json('Summary.json')
    counts={'exact':0, 'cash':0,'fraction':0}
    worst={'cash':0,'fraction':0}
    tolerance={'cash':.00001,'fraction':1e-8}
    def test(what,actual,expected,kind='exact'):
        counts[kind]+=1
        if kind=='exact' or expected is None:
            assert actual==expected,(what,actual,expected)
        else:
            err=abs(actual-expected)
            assert err<tolerance[kind],(what,actual,expected)
            worst[kind]=max(err,worst[kind])
    scope=reviewer['scope']
    left=a['breadth']['entire']
    test('months',a['coverage']['months'],scope['months'])
    test('observations',a['coverage']['observed_per_table']*2,scope['observed_returns'])
    for group,fields in [('top',('min','median','max')), ('all',('min','max'))]:
        for field in fields:
            test(group+'_'+field,left['leader_firms' if group=='top' else 'all_firms'][field],scope[group+'_'+field])
    assert set(reviewer['cases'])==set(a['cases']) and len(a['cases'])==24
    for name,ind in reviewer['cases'].items():
        lead=a['cases'][name]
        for n in ('12','16','126'):
            stats=lead[n]
            mapped={'min':'low','max':'high','min_start':'low_start','max_start':'high_start',
                    'worst_dd':'worst_draw'}
            for field,value in ind[n].items():
                if field.startswith('separate_'):
                    actual=stats['groups']['disjoint'][field.removeprefix('separate_')]
                elif field=='runs':
                    actual=len(stats['target_launch_runs'])
                else:
                    actual=stats[mapped.get(field,field)]
                kind='fraction' if field=='worst_dd' else 'cash' if field in ('min','max','median') else 'exact'
                test(name+'/'+n+'/'+field,actual,value,kind)
        test(name+'/paired',lead['paired_12']['hits'],ind['paired_12'])
        for s in ('spend_66','spend_126'):
            stats=lead[s]
            keys={'all_paid_keep_launch':'all_end_above','all_paid_keep_savings':'all_keep',
                  'all_paid_median_during_spending_gain':'median_profit_if_full',
                  'median_payments':'median_paid','max_payments':'maximum_paid',
                  'end_below_launch':'end_below','all_paid_always_above':'all_floor',
                  'joint':'all_both','misses':'missed','median_saved':'median_save',
                  'all_paid':'all_paid','n':'n','median_end':'median_end'}
            for field,target in keys.items():
                mode='cash' if target in ('median_profit_if_full','median_save','median_end') else 'exact'
                test(name+'/'+s+'/'+field,stats[target],ind[s][field],mode)
            test(name+'/'+s+'/lost_savings',stats['all_paid']-stats['all_keep'],ind[s]['all_paid_below_savings'])
        recent=lead['recent']
        for key,bucket in [('m12','first12'),('m16','first16'),('m126','company'),('m130','through_october')]:
            test(name+'/'+key,recent[bucket]['end'],ind['recent'][key],'cash')
        for key,bucket in [('losses','negative'),('hits_4000','hits'),('worst_month','worst'),('worst_date','worst_month')]:
            test(name+'/'+key,recent['company'][bucket],ind['recent'][key],'cash' if key=='worst_month' else 'exact')
        for key,bucket in [('paid','paid'),('saved','save_end'),('spend_end','end'),('spend_gain','profit')]:
            test(name+'/'+key,recent['spend'][bucket],ind['recent'][key],'exact' if key=='paid' else 'cash')
        if name.endswith('drift'):
            continue
        for k in ('1','3'):
            checks=ind['remove_'+k]
            for label in ('median','hits'):
                test(name+'/drop'+k+label,lead['126']['drop'+k][label],checks[label],'cash' if label=='median' else 'exact')
            test(name+'/drop'+k+'paid',lead['spend_126']['drop'+k]['all_paid'],checks['all_paid'])
            test(name+'/drop'+k+'recent',recent['drop'][k],checks['recent'],'cash')
    for style,group in reviewer['pairs'].items():
        for cost,checks in group.items():
            key=style+'/'+cost
            stats=a['paired'][key]
            for n in ('12','16','126'):
                test(key+'/'+n+'/beat',stats[n]['beat'],checks[n])
            test(key+'/beat_no3',stats['126']['beat_after_3_removed'],checks['top_removed3_gt_blend'])
            test(key+'/gap',stats['126']['median_paired_difference'],checks['median_gap_126'],'cash')
        for field in ('median','recent'):
            test(style+'/'+field,a['drag'][style][field],reviewer['drag'][style][field],'fraction')
        test(style+'/negative',a['paired'][style+'/free']['126']['n']-a['drag'][style]['positive'],
             reviewer['drag'][style]['negative'])
    return {'fields':sum(counts.values()),'checks':counts,'max_error':worst,'tolerances':tolerance,
            'cases':len(a['cases']),'main_sha256':evidence['summary_sha256'],
            'reviewer_sha256':sha((HERE/'independent/Rebuilt.json').read_bytes()),
            'verifier_sha256':sha(Path(__file__).read_bytes())}

if __name__=='__main__':
    record=audit()
    path=HERE/'Agreement.json'
    if path.exists():
        assert record==load_json('Agreement.json')
    else:
        with path.open('x',encoding='utf8') as f:
            json.dump(record,f,indent=2)
    print(record)
