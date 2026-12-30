from pathlib import Path
from fractions import Fraction as F
import hashlib, json,sys,subprocess
base=Path(__file__).resolve().parent
H=lambda b:hashlib.sha256(b).hexdigest()
def check(x):
    if not x:raise ValueError("comparison")
def fixed(p,h):
    data=p.read_bytes()
    check(p.resolve()==p and H(data)==h)
    return data
def replay():
    review=base.parent/'teams/balance_bounds_review'
    a=json.loads(fixed(base/'Checked.json','005d55b51afd6fe2fdbb3a30979d76c059e684754a6306426aedb631adec5ab8'))
    fixed(base/'compute.py',a['method'])
    independent=json.loads(fixed(review/'Check.json','6730a0a764eebab0d321ee4db1bda255f462d68d03b819db4137d54ef1bbc0b5'))
    fixed(review/'verify.py',independent['code_sha256'])
    result=subprocess.run([sys.executable,'-B','-I','-S',str(review/'verify.py')],check=True,capture_output=True,timeout=30)
    check(json.loads(result.stdout)==independent)
    check(independent['missing_position_sets_checked']==42504)
    n=0
    passive={}
    for mode in ['lower','standard','stress']:
        own=a['results'][mode];other=independent['modes'][mode]
        check(own['median']==F(other['median_complete_usd'])*10**6)
        check(own['all_median_times_two']==[F(v)*2000000 for v in other['median_all_24_usd_bounds']])
        check(own['complete']==other['completed']==19 and own['missing']==len(other['missing'])==5)
        check(own['positive_and_negative']==other['wins_and_losses'])
        for left,right in [('ahead','profitable'),('ahead_less_best','profitable_without_best'),
                 ('at_least_100','at_least_100_closes'),('ahead_at_100','at_least_100_and_beat_cash')]:
            check(own[left]==len(other[right]))
        for left,right in [('min_fraction','fewest_wins_as_fraction'),('max_fraction','most_wins_as_fraction')]:
            check({k.split('-later-')[0]:[w,t] for k,w,t in own[left]}==other[right])
        values=other['complete_by_balance']
        for r in own['rows']:
            key=r['key'].split('-later-')[0]
            check(key in values)
            row=values[key]
            check([r['positive'],r['flat'],r['negative'],r['balance'],r['sales'],r['without_best']+8000000]
                ==[row['wins'],row['flat'],row['losses'],row['ending_micro'],row['closes'],row['without_best_micro']])
            n+=1
        check(all(type(x['hold_sol'])is int for x in own["rows"]))
        passive[mode]=sum(t["net"]>t["hold_sol"] for t in own["rows"])
    check(n==57)
    proof=dict(complete_records=n,settings=3,matched_medians=True,matched_bounds=True,matched_counts=True,
        beat_same_size_sol=passive,review='6730a0a764eebab0d321ee4db1bda255f462d68d03b819db4137d54ef1bbc0b5',this_check=H(Path(__file__).read_bytes()),operator=H((base/'Checked.json').read_bytes()))
    data=(json.dumps(proof,sort_keys=True,indent=2)+'\n').encode()
    path=base/'Match.json'
    if not path.exists():
        with path.open('xb')as f:f.write(data)
    check(path.read_bytes()==data)
    print(n,passive,H(data))
if __name__=='__main__':replay()
