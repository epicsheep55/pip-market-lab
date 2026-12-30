from pathlib import Path
import sys,hashlib,json,datetime as dt
assert sys.version_info[:2]==(3,12) and __debug__
here=Path(__file__).resolve().parent
def read(p):
    return json.loads((here/p).read_bytes())
def digest(p):
    return hashlib.sha256((here/p).read_bytes()).hexdigest()
def save(p,data):
    blob=(json.dumps(data,indent=2,sort_keys=True)+'\n').encode('ascii')
    f=here/p
    if not f.exists() and sys.argv[1:]==['run']:
        with f.open('xb') as z:z.write(blob)
    assert blob==f.read_bytes()
def mark(net,legs,f):
    return 6474900+net+(10_000_000-legs*f)*6119//100000
def compare():
    saved=read('Evidence.json')
    review=read('review/Results.json')
    previous=review['cases_by_per_leg_bps']
    matches=0
    for name,filter_name,billed in [('base','L5000',2),('base_plus_processed_failure','L5000',3),('fixed_3100_each','USD3100',2)]:
        for bp in [0,10]:
            src=previous[name][str(bp)]
            grid=next(r for r in saved['hurdles'] if (r['sol_cents'],r['model'],r['billed'],r['bp'])==(6000,filter_name,billed,bp))
            assert src['minimum_resale_for_strict_gain_micro_usdc']==grid['needed_sale']
            assert (grid['first_rise_ppm']+99)//100==src['whole_bps_first_strict_gain_after_rounding']
            matches+=2
    assert saved['example'][0]['lot']==previous['base']['10']['entry_quantity_lamports']
    exact=previous['base_plus_unreturned_deposit_liquid_only']['10']['minimum_resale_for_strict_gain_micro_usdc']
    rounded=saved['setup'][0]['first_positive_unreturned']
    assert exact==665869 and rounded==665870
    return dict(common_thresholds=matches,same_lot=True,exact_deposit_first_gain=exact,ceil_deposit_first_gain=rounded)
def main():
    assert sys.argv[1:] in (['run'],['check'])
    sources=['Supplement.md','supplement.py','Freeze.json','Receipt.json','Evidence.json','review/Results.json','../../sol_case/Ledger.json']
    hashes={n:digest(n) for n in sources}
    f=here/'SupplementSeal.json'
    if not f.exists() and sys.argv[1:]==['run']:
        save(f.name,dict(at=dt.datetime.now(dt.UTC).isoformat(),files=hashes))
    assert hashes==read(f.name)['files']
    assert digest('../../sol_case/Ledger.json')==read('Freeze.json')['files']['sol_case/Ledger.json']
    assert digest('Evidence.json')==read('Receipt.json')['evidence']
    evidence=read('Evidence.json')['historical']['modes']
    seller=evidence['seller']['bp']['10']['scenarios']
    passive=evidence['passive']['bp']['10']['scenarios']
    n=evidence['seller']['n']
    start=read('../../sol_case/Ledger.json')['8000000/full/standard/seller']
    cash_effect=[]
    for row in start:
        units=400000*999*100000000//row[4]
        cash_effect.append(units*row[5]*999//10**14-400000)
    assert len(cash_effect)==n and sum(cash_effect)==seller['0']['event'] and sum(cash_effect)-max(cash_effect)==seller['0']['less_best']
    h=passive['0']['event']
    results={}
    for remove in [False,True]:
        for failure in [0,1]:
            name=('omit_highest' if remove else 'all')+('_plus_fee' if failure else '')
            pre=sum(cash_effect)-remove*max(cash_effect)
            legs=2*(n-remove)+failure
            rows=[]
            for f in range(50001):
                a=mark(pre,legs,f)
                p=mark(h,2,f)
                if str(f) in passive:
                    assert p==passive[str(f)]['marked']
                    if not remove and not failure:assert a==seller[str(f)]['marked']
                rows.append(dict(f=f,active=a,passive=p,vs_passive=a-p,vs_initial=a-7086800,vs_cash=a-8000000))
            bounds={}
            for k in ['vs_passive','vs_initial','vs_cash']:
                wins=[r['f'] for r in rows if r[k]>0]
                assert wins==list(range(len(wins)))
                bounds[k]=dict(last=max(wins) if wins else None,at=rows[max(wins)][k] if wins else None,
                               next=rows[len(wins)][k] if len(wins)<len(rows) else None)
            results[name]=dict(n=n-remove,legs=legs,bounds=bounds,examples=[rows[f] for f in [0,5000,21000,50000]])
    data=dict(seal=digest('SupplementSeal.json'),review=compare(),results=results)
    save('Supplement.json',data)
    print(data['review'])
    for k,r in results.items():print(k,r['bounds'],r['examples'][1])
if __name__=='__main__':main()
