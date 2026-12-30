"""Compare both sealed calculations on the common measurement units."""
from pathlib import Path
from decimal import Decimal as D
import csv,json,hashlib,sys
ROOT=Path(__file__).resolve().parent
files={}
def read(name):
    b=(ROOT/name).read_bytes()
    files[name]=hashlib.sha256(b).hexdigest()
    return json.loads(b) if name.endswith('.json') else list(csv.DictReader(b.decode().splitlines()))
def verify():
    cases=read('Results.json')
    detail=read('Tickets.json')
    audit=read('independent/Results.json')
    assert audit['absent']==audit['invalid']==audit['unpriced']==0
    assert audit['entry_count']==len(detail['details'])==266
    assert audit['vacancy']['slot']==cases['best_index']+1
    keys={'varies':'reversible','same':'identical','ineligible':'close','odd':'odd','overlap':'next_decision'}
    exits={}
    for g in detail['groups']:
        for i in g['slots']:
            assert i not in exits
            exits[i]=keys[g['why']]
    assert len(exits)==266
    assert {keys[k]:v for k,v in cases['slots'].items()}==audit['classification_by_slot']
    results=read('independent/Rows.csv')
    seen=set()
    for r in results:
        i=int(r['slot'])-1
        j=detail['details'][i]
        kind={'original':'normal','reversed':'reversed'}[r['version']]
        bp=r['adverse_bp']
        key=(i,kind,bp)
        assert key not in seen and bp in {'10','40'}
        seen.add(key)
        assert j['i']==i and j['decision']==r['decision_utc']
        assert j['name' if kind=='normal' else 'other']==r['symbol']
        assert r['exclusion']==exits[i]
        fields=['units','debit','exit_utc','credit','net']
        for k,v in zip(fields,j[kind+'_'+bp],strict=True):
            assert (r[k]==v if k=='exit_utc' else D(r[k])==D(v))
    assert len(seen)==1064
    monthly=read('independent/Months.csv')
    assert len({(r['case'],r['month']) for r in monthly})==len(monthly)==68
    for r in monthly:
        t=cases['cases'][r['case']]['monthly'][r['month']]
        assert int(r['switchable_pairs'])*2==t['varies']
        for k1,k2 in [('normal','original_net'),('reverse','reversed_net'),('difference','original_minus_reversed')]:
            assert D(t[k1])==D(r[k2])
    assert len(audit['results'])==4 and set(cases['cases'])=={k['case']for k in audit['results']}
    for b in audit['results']:
        a=cases['cases'][b['case']]['aggregate']
        for k,v in {'original':'unchanged_cash','fixed_original':'unchanged_gain','eligible_months':'switch_months','better_months':'won',
            'worse_months':'lost','combinations':'schedules','fully_funded':'affordable','not_funded':'unavailable',
            'min_prebuy_funded':'minimum_prebuy_of_affordable'}.items():
            assert D(a[k])==D(b[v])
        assert a['not_funded']==0
        for sub,v in [('against_pip','vs_unchanged_bounds'),('against_cash','vs_cash_bounds')]:
            for k in ['above','below','equal']:
                assert [a[sub][k]]*2==b[v][k]
        for k,v in {'fully_funded_low':'minimum','full_median':'median','fully_funded_high':'maximum'}.items():
            assert D(a[k])==D(b['affordable_distribution'][v])
        assert D(a['ticket_mean'])+8==D(b['affordable_distribution']['mean'])
        assert D(a['fixed_opposite'])+8==D(b['hypothetical_only_if_unavailable']['all_switched_cash'])
    return dict(ticket_versions=len(results),monthly_records=len(monthly),cases=len(audit['results']),
                per_ticket=['symbol','decision','class','units','debit','exit','credit','net'],files=files)
if __name__=='__main__':
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12) and __debug__
    p=ROOT/'Agreement.json'
    data=(json.dumps(verify(),sort_keys=True,indent=2)+'\n').encode()
    if sys.argv[1:]==['--write']:
        with p.open('xb')as f:f.write(data)
    assert p.read_bytes()==data
    print(data.decode())
