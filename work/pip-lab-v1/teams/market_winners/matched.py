"""Pre-specified matching subset and reconciliation of adverse cases."""
import sys
from pathlib import Path
from statistics import median
import datetime as dt
import json
sys.path.insert(0,str(Path(__file__).resolve().parent))
from engine import (HERE,CALENDAR,START,RECENT,load_json,sha,reinvest,spend,load_file,eras)
from verify import audit

def matched(table):
    accounts={}
    for rule in ('top','blend'):
        cases={}
        for n in (12,16):
            ends=[reinvest(table,rule,'base',i,n)[0][-1] for i in range(RECENT,RECENT+126-n+1)]
            out={'n':len(ends),'low':min(ends),'high':max(ends),'low_start':CALENDAR[RECENT+ends.index(min(ends))],
                 'high_start':CALENDAR[RECENT+ends.index(max(ends))], 'median':median(ends),
                 'hits':sum(v>=START+n*4000 for v in ends),'losses':sum(v<START for v in ends)}
            if n==12:
                out.update(pairs=len(ends)-12,both=sum(a>=88000 and b>=88000 for a,b in zip(ends,ends[12:])))
            else:
                assert CALENDAR[RECENT+len(ends)-1]=='2025-03'
                out.update(march_2025=ends[-1])
            cases[str(n)]=out
        accounts[rule]=cases
    drag=[]
    tests=dict(eras(126))['2000-2026']
    for i in tests:
        top,blend=(reinvest(table,k,'free',i,126)[0][-1] for k in ('top','blend'))
        drag.append(1-(blend/top)**(1/126))
    chosen=drag[tests.index(RECENT)]
    accounts['cost']={'n':len(tests),'drag':chosen,'rank':1+sum(v>chosen for v in drag),
                      'ties':sum(v==chosen for v in drag)}
    return accounts

def crosscheck(tables):
    main=load_json('Summary.json')
    review=load_json('independent/eras/Result.json')
    adverse=load_json('independent/boundary/Result.json')
    checks=0
    def compare(v,w):
        nonlocal checks
        if isinstance(w,float):
            assert abs(v-w)<.00001,(v,w)
        else:
            assert v==w,(v,w)
        checks+=1
    for section in ['eras','boundary']:
        path=HERE/'independent'/section
        seal=json.loads((path/'Seal.json').read_bytes())
        assert all(sha((path/f).read_bytes())==val for f,val in seal['hashes'].items())
    for year,group in review['periods'].items():
        era=year[:4]+'-'+year[-7:-3]
        ix=dict(eras(186))[era]
        for key,stats in group.items():
            style,cost=key.split('/')
            pairs=main['paired'][key]['126']['groups'][era]
            compare(pairs['n'],stats['n'])
            compare(pairs['beat'],stats['top_beats_blend'])
            for rule in ('top','blend'):
                leaf=main['cases'][key+'/'+rule]
                for field in ('median','losses','hits'):
                    compare(leaf['126']['groups'][era][field],stats[rule][field])
                spend_stats=leaf['spend_126']['groups'][era]
                reviewer=stats[rule]['spending']
                for field,target in {
                     'n':'n','all_paid':'all_paid','end_below':'end_below_launch','all_keep':'all_paid_keep_savings',
                     'all_floor':'all_paid_always_above','all_both':'joint','median_paid':'median_payments',
                     'missed':'misses','median_end':'median_end'}.items():
                    compare(spend_stats[field],reviewer[target])
                compare(spend_stats['all_paid']-spend_stats['all_end_above'],reviewer['full_below_launch'])
                loss=sum(spend(reinvest(tables[style],rule,cost,i)[0],126)['profit']<0 for i in ix)
                compare(loss,reviewer['loss_during_spending'])
    era_checks=checks
    all_paid=[]
    for i in range(len(CALENDAR)-185):
        account=spend(reinvest(tables['VW'],'top','base',i)[0],126)
        if account['all_paid']:
            all_paid.append((i,account))
    used=[a['save_end']-a['end'] for _,a in all_paid if not a['kept_save']]
    compare(len(all_paid),adverse['all_paid'])
    compare(len(used),adverse['below_savings'])
    compare(median(used),adverse['median_depletion_if_below_savings'])
    compare(sum(a['profit']<0 for _,a in all_paid),adverse['during_spending_loss_count'])
    compare(min(a['profit'] for _,a in all_paid),adverse['worst_during_spending_profit'])
    (i,a),=[(i,a) for i,a in all_paid if a['below_at_end']]
    details=adverse['unique_end_below_40000']
    for field,val in dict(launch=CALENDAR[i],first_payment=CALENDAR[i+126],last_payment=CALENDAR[i+185],
                          saved=a['save_end'],terminal=a['end'],end_shortfall=START-a['end'],
                          spending_gain=a['profit']).items():
        compare(val,details[field])
    return dict(era_fields=era_checks,adverse_fields=checks-era_checks)

if __name__=='__main__':
    assert audit()==load_json('Agreement.json')
    assert all(sha((HERE/p).read_bytes())==v for p,v in load_json('MatchedSeal.json')['files'].items())
    data=load_file(sys.argv[1])
    result={style:matched(data[style]) for style in ('VW','EW')}
    result['checks']=crosscheck(data)
    print(result)
    file=HERE/'Matched.json'
    if file.exists():
        assert result==load_json('Matched.json')
    else:
        with file.open('x',encoding='utf8') as f:
            json.dump(result,f,indent=2)
