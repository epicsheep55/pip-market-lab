"""Post-result 53-month timing challenge on unaltered lead cash flows."""
from collections import defaultdict
from compare import keyed, ACCT, P
from rebuild import HERE, digest, json, csv, D, GOAL, Z, write

if __name__=='__main__':
    groups = defaultdict(list)
    accounts = keyed(HERE/'Rebuilt.csv',ACCT)
    with (P/'Months.csv').open(encoding='ascii',newline='') as f:
        for r in csv.DictReader(f):
            if (r['start']=='2017-01' and r['cost']=='standard' and r['mode']!='retain'
                    and r['contribution'] in ('1000','2000') and r['month']>='2022-01'):
                groups[ACCT(r)].append(r)
    assert len(groups)==28
    results = []
    for key,items in sorted(groups.items()):
        expected = accounts[key]
        jan,*remainder = items
        assert len(remainder)==53 and jan['month']=='2022-01'
        assert remainder[0]['month']=='2022-02' and remainder[-1]['month']=='2026-06'
        assert D(jan['released'])==0 and D(jan['external_spent'])<GOAL
        earned = D(jan['external_spent'])
        pending = D(remainder[-1]['allocated'])
        pay = [D(it['external_spent']) for it in remainder]
        proceeds = [D(it['allocated']) for it in items[:-1]]
        assert all(D(it['released'])==x for it,x in zip(remainder,proceeds,strict=True))
        receipts = [a+b for a,b in zip(pay,proceeds,strict=True)]
        full = sum(x>=GOAL for x in receipts)
        bill_gap = sum(max(Z,GOAL-x) for x in receipts)
        surplus = sum(max(Z,x-GOAL) for x in receipts)
        assert sum(pay)+earned == D(expected['external_spent'])
        assert full == int(expected['full_available'])
        assert pending == D(expected['pending'])
        assert bill_gap + GOAL-earned == D(expected['available_gap'])
        assert sum(proceeds)+pending==D(expected['allocated'])
        assert sum(receipts)+bill_gap-surplus==53*GOAL
        results.append(dict(strategy=key[1],contribution=key[3],mode=key[4],
                    january_external_excluded=earned, january_allocation=D(jan['allocated']),
                    eligible=53,full=full,earned=sum(pay),released=sum(proceeds),
                    total_available=sum(receipts),unmet=bill_gap,excess=surplus,june_pending=pending,
                    phase_gain_54=expected['phase_gain'],allocations_54=expected['allocated']))
    write('Timing.csv',results)
    receipt = {'rows':len(results),'source':digest(P/'Months.csv'),
               'files':{s:digest(HERE/s) for s in ('Timing.csv','Timing.md','timing.py','Rebuilt.csv')}}
    (HERE/'Timing.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='ascii')
