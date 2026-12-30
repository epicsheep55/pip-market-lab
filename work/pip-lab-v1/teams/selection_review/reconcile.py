"""Link the independent implementations and enforce the scope of the decision checks."""
from rehearsals import *
from collections import Counter

def table(name):
    return list(csv.DictReader((HOME/name).read_text(encoding='utf-8').splitlines()))
def verify():
    receipt=read(HOME/'receipt.json')
    second=read(HOME/'cash/receipt.json')
    independent_tests=read(HOME/'cash/tests.json')
    assert h(HOME/'cash/receipt.json')==receipt['hashes']['cash_receipt']==independent_tests['audit_receipt_sha256']
    assert h(HOME/'cash/accounts.csv')==second['accounts_csv_sha256']
    assert h(HOME/'cash/audit.py')==second['source_sha256']
    assert h(HOME/'cash/test_cash.py')==independent_tests['script_sha256']
    for k,v in receipt['hashes'].items():
        if k!='cash_receipt': assert h(HOME/k)==v
    assert receipt['source_checks']['result_sha256']==second['matched_result_sha256']==h(RUN/'results.json')
    assert receipt['source_checks']['pin']==second['hashes']['round2b_protocol']==PIN
    assert receipt['cross_basket_shortlist']==second['research_shortlist']==[]
    frozen=read(RUN/'results.json')['outcome']
    cases=table('accounts.csv')
    accounts={(r['basket'],r['policy'],r['cost'],r['split']):r for r in cases}
    reported={(g,x['policy'],x['scenario'],x['division']):x for g,data in frozen.items() for x in data['portfolios']}
    cash={(row['basket'],row['policy'],row['fee'],row['division']):row for row in table('cash/accounts.csv')}
    assert len(accounts)==len(reported)==len(cash)==225 and set(accounts)==set(cash)==set(reported)
    unresolved=table('open_positions.csv')
    pending={(r['basket'],r['policy'],r['cost'],r['split']):r for r in unresolved}
    assert len(unresolved)==len(pending)==45 and len({(r['asset'],r['entry'],r['missing']) for r in unresolved})==1
    for key,row in accounts.items():
        x=reported[key]
        y=cash[key]
        assert sha(encode(x))==y['account_sha256']
        assert row['net']==y['total_net'] and row['closes']==y['closes']
        assert row['draw']==y['draw'] and row['high']==y['settled_peak'] and row['locked']==y['locked']
        assert row['without_best_sale']==y['without_best_trade'] and row['without_best_month']==y['without_best_month']
        assert row['months_priced']==y['fully_valued_months'] and row['months_fully_idle']==y['idle_choices']
        assert int(row['cash_after_closed_sales'])==8000000+int(y['closed_net'])
        if key in pending:
            assert row['net']=='' and pending[key]['spendable_growth_if_two_fixed_fees_reserved']==y['growth_after_pending_ticket_and_both_fees']
        else: assert row['net']!=''
    decisions=table('dates.csv')
    flags=table('ranking.csv')
    suspensions=table('suspensions.csv')
    assert len(decisions)==35 and len(flags)==420 and len(suspensions)==8
    assert sum(bool(x['gap_months']) for x in flags)==36
    assert sum(bool(x['resilient']=='1') for x in flags)==3 and all(x['proof']=='0' for x in flags)
    assert len(table('rehearsal_gaps.csv'))==14
    stand={k:v for k,v in reported.items() if k[2:] == ('standard','no_split')}
    for g in groups:
        sched=[d for d in decisions if d['basket']==g]
        entries=[b for b in suspensions if b['basket']==g]
        for ban in entries:
            idx=next(i for i,d in enumerate(sched) if d['asof']==ban['month'])
            assert idx>0 and sched[idx-1]['retire']==ban['banned_rule'] and sched[idx]['retire']!=ban['banned_rule']
            if idx+1<len(sched):
                assert sched[idx+1]['blocked']!=ban['banned_rule']
        if g=='majors':
            delta=sum(int(x['retire_minus_positive']) for x in entries)
            assert delta==stand[g,'retire','standard','no_split']['net']-stand[g,'positive','standard','no_split']['net']
        assert receipt['baskets'][g]['accounts']['sol']==second['group'][g]['single_SOL']
    assert all(h(HOME/filename)==receipt['hashes'][filename] for filename in ('date_checks.py','audit.py','rehearsals.py'))
    c=Counter()
    for g in groups:
        c.update(receipt['baskets'][g]['leakage_and_boundaries'])
    assert c['past_only_prefix_replays']==c['current_and_future_mutations']==35
    assert c['subsequent_rank_positive_controls']==33
    assert c['synthetic_gap_exclusions']==c['synthetic_empty_exclusions']==420 and c['synthetic_threshold_checks']==18
    report={'decision':'Selection evidence and account reconstruction pass. No research candidate qualified.',
            'scope':'Previously examined historical paper runs. Account and trade counts include repeated conditions.',
            'source_sha256':h(RUN/'results.json'),'independent_account_hashes_matched':len(accounts),
            'known_account_net':sum(r['net']!='' for r in cases),'unknown_account_net':len(pending),
            'incidents_shared_by_unresolved_accounts':1,'independent_synthetic_tests':independent_tests['passed'],
            'ranking_checks':dict(c),'suspensions':len(suspensions),'calendar_dates':len(decisions),'ranks':len(flags),
            'digests':{f:h(HOME/f) for f in ('receipt.json','cash/receipt.json','cash/tests.json','cash/accounts.csv','cash/README.md','reconcile.py')}}
    write('reconciliation.json',report)
    print(json.dumps(report,indent=2))
if __name__=='__main__':
    verify()

