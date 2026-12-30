"""Read-only audit of both paired tables and their earlier coverage and leader controls."""
import csv
import sys
from collections import Counter
from itertools import product
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from dated import HERE,LATE,OPEN,check,load,sha,seal,store

EXPECTED={
    'late':'69a2761b8e95de17f14c0124754ce2a1e0c9bd7e84cb2816bb41ecb736fa3625',
    'opening':'123dc4e3cedb502e2408dfa6da7b5c34d55d845ecb8d6b24b9bb7b250852ce13',
}


def table(folder,name):
    with (folder/(name+'.csv')).open(encoding='ascii',newline='') as fp:
        return list(csv.DictReader(fp))


def validate(slice_name,folder,pin):
    path=HERE/(slice_name+'.json')
    check(EXPECTED[slice_name]==sha(path),'independent replay')
    src=load(path)
    a,b=src['marks_micro']
    baseline=load(folder/'reconstruction.json')['details']
    flagged=(baseline['preselection']['flagged'] if folder==LATE else baseline['summary']['modern'])
    leader=table(folder,'leader')
    cover=table(folder,'coverage')
    prior,actual=src['scenarios'][::2],src['scenarios'][1::2]
    moves=src['transitions']
    check(src['seal']==pin and src['leader_extension'] is True,'input')
    counts=Counter()
    leader_moves=Counter()
    gains=Counter()
    alternatives=src['alternatives']
    settings=product((620000,420000),('reference','standard','stress'),('reuse','target','target_bridge'))
    for item,u,v,step,old,all_old in zip(settings,prior,actual,moves,leader,cover,strict=True):
        ticket,kind,accounts=item
        check(int(old['ticket'])==ticket and int(old['accounts'])==('reuse','target','target_bridge').index(accounts),
              'control key')
        check(u['single']['reserve']==int(old['budget']) and u['single']['locked']==int(old['deposit']),
              'control leader')
        for key,field in [('priced','priced'),('capacity','blocked'),('unpriced','unsold'),('unavailable','unavailable')]:
            check(u['coverage']['outcomes'][key]==int(all_old[field]),'control funding')
        check(u['coverage']['spendable']['gains']==int(all_old['spendable_positive'])
              and u['coverage']['economic']['gains']==int(all_old['economic_positive']),'control gains')
        for r,rate in ((u,2575),(v,5080)):
            check((r['input'],r['case'],r['accounts'],r['rent'])==(*item,rate),'scenario keys')
            def up(lamports,mark=a):
                return -(-lamports*mark//1000000000)
            def deposit(size):
                total=up((size+128)*rate) if accounts!='reuse' else 0
                return total+(up(293*rate) if accounts=='target_bridge' else 0)
            fees=100000 if kind=='stress' else 50000
            spend=ticket+2*up(fees)
            first=deposit(170)
            other=deposit(165)
            total=(flagged if spend+first<=800000 else 0)+(
                      alternatives-flagged if spend+other<=800000 else 0)
            s,c,cash=r['single'],r['coverage'],r['cash']
            check(s['locked']==first and s['reserve']==spend+first and s['budget']==(spend+first<=800000),
                  'two separately rounded deposits')
            check(s['fees']==up(fees)+up(fees,b) and c['budget_fits']==total,'charges and flags')
            occ=c['outcomes']
            check(sum(occ.values())==alternatives==c['opportunities'] and
                  occ['unavailable']==alternatives-c['purchases']['priced'] and
                  occ['priced']+occ['unpriced']==sum(c['sales'].values()) and
                  0<=occ['capacity']<=alternatives-total,'denominators')
            for k in ('spendable','economic'):
                summary=c[k]
                check(summary['gains']+summary['losses']+summary['flat']==occ['priced'] and
                      (summary['total'] is None)==(occ['priced']==0),'only priced')
            if occ['priced']:
                check(c['spendable']['total']==c['economic']['total']-c['held']
                      and c['network']==s['fees']*occ['priced'],'priced charges')
            state=s['result']
            counts[state]+=1
            check((state=='capacity')==(not s['budget']),'leader purchase available')
            if state=='priced':
                check(s['spendable']==s['returned']-ticket-s['fees']-first
                      and cash['cash_after_sale']==8000000+s['spendable'],'leader cash')
            else:
                check('returned' not in s and 'spendable' not in s and 'economic' not in s
                      and cash['cash_after_sale'] is None and cash['spendable'] is None,'no imputed result')
            if state=='capacity':
                check(cash['cash_after_purchase'] is None,'no blocked debit')
        changes=step['all_outcomes']
        left,right=Counter(),Counter()
        for pair,n in changes.items():
            x,y=pair.split(' to ')
            left[x]+=n
            right[y]+=n
        check(left==Counter(u['coverage']['outcomes']) and right==Counter(v['coverage']['outcomes']),
              'transition marginals')
        check(sum(step['old_gains'].values())==u['coverage']['spendable']['gains']
              and step['old_gains'].get('still positive',0)==v['coverage']['spendable']['gains'],
              'gain count changes')
        leader_moves[step['leader']]+=1
        if u['cash']['spendable'] is not None and u['cash']['spendable']>0:
            gains['blocked' if v['cash']['spendable'] is None else 'retained'
                  if v['cash']['spendable']>0 else 'nonpositive']+=1
    check(src['integer_checks']==36*alternatives,'integer checks')
    return dict(scenarios=len(src['scenarios']),paired_cases=len(moves),leader_states_both_rates=dict(counts),
                leader_transitions=dict(leader_moves),leader_gains_from_lower_rate=dict(gains),
                choice_checks=src['integer_checks'],prior_full_fields=src['prior_fixture_fields_checked'],
                control_coverage=sha(folder/'coverage.csv'),control_leader=sha(folder/'leader.csv'))


if __name__=='__main__':
    pin=seal()
    out={name:validate(name,folder,pin) for name,folder in (('late',LATE),('opening',OPEN))}
    print(store('audit.json',dict(script=sha(HERE/'audit.py'),seal=pin,slices=EXPECTED,checks=out)))
