"""Check both additional experiments, using the plans frozen in FollowupSeal.json."""
from collections import defaultdict
from itertools import groupby
from basket import BRIDGE,HOME,table
from compare import Check
from followup import advances,freeze,good,later_pay

A = ('start','strategy','cost','contribution','shock','omit','rule')
T = ('strategy','cost','contribution','pay','shock','omit')
G = ('strategy','contribution','cost','group')


def key(row,fields):
    return tuple(int(row[n]) if n in ('contribution','pay') else row[n] for n in fields)


def groups(folder,fields):
    grouped = {}
    for k,v in groupby(table(BRIDGE/folder/'Months.csv'),lambda r:key(r,fields)):
        assert k not in grouped
        grouped[k] = list(v)
    return grouped


def actual(folder,name,fields):
    result = {}
    for r in table(BRIDGE/folder/name):
        k = key(r,fields)
        assert k not in result
        result[k] = r
    return result


def compare():
    freeze()
    chk = Check()
    adv = actual('advance','Accounts.csv',A)
    months = groups('advance',A)
    matched = 0
    for k,a,h in advances():
        chk.check('advance_accounts',k,adv.pop(k),a,A)
        for lead,r in zip(months.pop(k),h,strict=True):
            chk.check('advance_months',k+(r['n'],),lead,r,A)
        matched += k[-1]=='month_end'
    assert not adv and not months
    salary = actual('takehome','Accounts.csv',T)
    records = groups('takehome',T)
    thresholds = actual('takehome','Thresholds.csv',G)
    cells = defaultdict(lambda:defaultdict(list))
    same = count = 0
    for k,a,h in later_pay():
        strategy,cost,saved,pay,shock,omit = k
        a.update(supplied=a['principal'],final_cash=a['closing'],bills_ok=not a['gap'],all_goals=good(a))
        same += pay==saved
        count += len(h)
        chk.check('pay_accounts',k,salary.pop(k),a,T)
        if pay in (1000,2000):
            for lead,r in zip(records.pop(k),h,strict=True):
                chk.check('pay_months',k+(r['n'],),lead,r|dict(released=r['release_prior']),T)
        for fee in (cost,'both'):
            cells[strategy,saved,fee,'all'][pay].append(a)
            if shock=='steady' and omit=='none':
                cells[strategy,saved,fee,'base'][pay].append(a)
    assert not salary and not records
    across_bills = across_full = 0
    for k,grid in cells.items():
        assert len(grid)==21 and len(set(map(len,grid.values())))==1
        b = sorted(p for p,g in grid.items() if all(a['bills_ok'] for a in g))
        w = sorted(p for p,g in grid.items() if all(a['all_goals'] for a in g))
        if k[2:]==('both','all'):
            across_bills += bool(b)
            across_full += bool(w)
        out = dict(conditions_per_amount=len(grid[0]),bills_ok_first=b[0] if b else '',
                   bills_ok_amounts=' '.join(map(str,b)),all_goals_first=w[0] if w else '',
                   all_goals_amounts=' '.join(map(str,w)))
        chk.check('pay_thresholds',k,thresholds.pop(k),out,G)
    assert not thresholds
    assert chk.rows=={'advance_accounts':1320,'advance_months':48240,
                      'pay_accounts':2520,'pay_months':12960,'pay_thresholds':72}
    assert (matched,same,count)==(264,120,136080)
    paths = [BRIDGE/folder/name for folder in ('advance','takehome') for name in ('Accounts.csv','Months.csv')]
    paths += [BRIDGE/'takehome/Thresholds.csv'] + [HOME/n for n in
              ('FollowupSeal.json','check_followup.py','Advanced.csv','LaterPay.csv','Thresholds.csv','Wealth.csv')]
    chk.finish('FollowupAgreement.json',paths,dict(advance_controls=matched,takehome_controls=same,
               takehome_months_reconstructed=count,takehome_months_published=12960,
               across_both_costs_and_all_stresses=dict(groups=12,bills=across_bills,all_conditions=across_full)))


if __name__=='__main__':
    compare()
