"""Compare sealed computations with two explicit meanings of the window diagnostic."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from count import check, HERE, read, once, H
from score import run, ADMISSIONS

reader=HERE.parent/'teams/prior_margin_review'
tag={
    HERE/'Scores.json':'ae898e5975138779e823e9828cabbf3205794f268d4c0108dfa17f2825ff5022',
    HERE/'Counts.json':ADMISSIONS,
    reader/'Verification.json':'917b938e3e3c398d5bd4a10b736bc64e92a33e32bdbc277b074c602365f56183',
    reader/'Totals.json':'489424079cf155c179c397821401a521f83f4b7b15a4ff575b7af31245b260dc',
    reader/'Decisions.json':'e57fd196095a0ef98f86c8fc6665bf9508bb87d14e0f0ffafa690c91628f4838'
}

def compare(a,plan,ver,b,how):
    check(a['eligible']==b['eligible'] and not any(a['eligible'].values()))
    check(a['symbols']==ver['retained_symbol_counts'])
    check(set(a['paths'])==set(plan['paths'])==set(b['paths'])==set(how))
    diffs=[]
    for k,v in a['paths'].items():
        p=plan['paths'][k]
        check(p['admissions']==['keep' if item=='admit' else item for item in how[k]])
        check(p['final_decision']==b['paths'][k]['unresolved_decision'])
        # Operator and reader report the 100-sale condition at distinct steps.
        p2=dict(v)
        if k.endswith('/later'):
            p2['meets_window_conditions'] &= v['retained_100']
        if p2!=v:diffs.append(k)
        check(p2==b['paths'][k])
    check(diffs==['majors/10/later'])
    return dict(inputs={p.name:v for p,v in tag.items()},comparison=H(Path(__file__).read_bytes()),decisions=sum(map(len,how.values())),
          windows=len(how),unpriced=sum(r['unresolved'] for r in a['paths'].values()),admit_translation=sum(t.count('admit') for t in how.values()),joint_passes=sum(a['eligible'].values()),
          applied_sale_count_at_window_instead_of_joint_check=diffs,verified=True)
if __name__=='__main__':
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    data=[json.loads(read(f,h))for f,h in tag.items()]
    check(data[0]==run())
    res=compare(*data)
    print(once('Match.json',res),res)
