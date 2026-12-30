"""Post-seal field comparison. Read the operator's JSON as data only."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from dated import HERE,LAB,LATE,OPEN,check,compare,load,seal,sha,store

SOURCE=LAB/'rate_cases'


def subset(row):
    return {k:v for k,v in row.items() if k not in ('rent','cash')}


def verify():
    audit=load(HERE/'audit.json')
    check(sha(HERE/'audit.json')=='7ad003e8839080c3e1ceef3b9c0e5bb3fd173a4a35464f4b75f1de70f6c7fe26'
          and audit['seal']==seal() and sha(HERE/'audit.py')==audit['script'],'independent checks')
    check(sha(LATE/'comparison.json')=='e5b771ae98f2f27abd6355e9e5ce7a1c7c433f6b34fc6c4cda614d93c9ac9133' and
          sha(OPEN/'comparison.json')=='acf412cad264c13ce9aa2b467f0abd863435382d87a30605b114941157973e77',
          'prior reconstructions')
    report=SOURCE/'Dated-2.json'
    check(sha(report)=='3e21ac5868dda20a95e7f0ab222c079a829b9735011fcb285a6da9d0d360248c','operator')
    actual=load(report)
    design=load(SOURCE/'Design-2.json')
    for name,digest in design['files'].items():
        if name.startswith('rate_cases/'):
            check(sha(LAB/name)==digest,'local operator source')
    expected=dict(seal=sha(SOURCE/'Design-2.json'),rate=5080,periods={})
    receipt={}
    for period,indep in [('early','opening'),('late','late')]:
        evidence=HERE/(indep+'.json')
        check(sha(evidence)==audit['slices'][indep],'replay')
        source=load(evidence)
        folder,dname,rname,ds,rs=design['archives'][period]
        check(sha(LAB/folder/dname)==ds and sha(LAB/folder/rname)==rs,'prior study')
        baseline=load(LAB/folder/rname)['results']
        old=[subset(v) for v in source['scenarios'] if v['rent']==2575]
        dated=[subset(v) for v in source['scenarios'] if v['rent']==5080]
        old_match=compare(old,baseline['scenarios'],'previous scenarios')
        flags=0
        if period=='early':
            summary=load(OPEN/'reconstruction.json')['details']['summary']
            diagnostic=load(OPEN/'diagnostic.json')['details']
            compare(summary['all_labels'],diagnostic['original_labels'],'original route-first counts')
            summary['all_labels']=diagnostic['formula_first_labels']
            flags=2
        else:
            summary=load(LATE/'comparison.json')['details']['summary']
        check((source['alternatives'],source['leader_slots'],source['leader_transactions'],source['leader_extension'])
              ==(summary['choices'],summary['lead']['slots'],summary['lead']['transactions'],summary['lead']['modern']),
              'selection')
        compare(summary,baseline['summary'],'unchanged selection')
        counts=Counter()
        ignored=0
        target=actual['periods'][period]
        for a,b,t,test in zip(old,dated,source['transitions'],target['scenarios'],strict=True):
            b['transitions']=t['all_outcomes']
            b['hypothetical_if_ignored']=None
            if a['single']['result']=='priced' and b['single']['result']=='capacity':
                # This is an excluded, unconstrained arithmetic cross-check only.
                b['hypothetical_if_ignored']=a['single']['returned']-b['input']-b['single']['fees']-b['single']['locked']
                ignored+=1
                check('spendable' not in b['single'] and 'returned' not in b['single'],'blocked proceeds')
            for field in b:
                counts[field]+=compare(b[field],test[field],field)
        values=dict(prices=source['marks_micro'],summary=summary,scenarios=dated)
        expected['periods'][period]=values
        total=compare(values,target)
        receipt[period]=dict(prior_scenario_fields=old_match,new_scenario_fields=sum(counts.values()),
                              breakdown=dict(counts),all_fields=total,excluded_counterfactuals=ignored,
                              harmonized_prior_reason_counts=flags)
    fields=compare(expected,actual)
    check(sum(x['all_fields'] for x in receipt.values())+2==fields,'all values')
    tests=[]
    for group,index,field,key in [('late',5,'single','reserve'),('late',5,'coverage','budget_fits'),
                                  ('late',5,'transitions','priced to capacity'),('early',1,'single','quantity'),
                                  ('early',1,'single','zero_spendable'),('late',14,None,'hypothetical_if_ignored')]:
        changed=deepcopy(actual)
        row=changed['periods'][group]['scenarios'][index]
        record=row[field] if field else row
        record[key]=(record[key] or 0)+1
        try:
            compare(expected,changed)
        except ValueError:
            tests.append(key)
    check(len(tests)==6,'sensitivity')
    return dict(audit=sha(HERE/'audit.json'),inputs=audit['slices'],operator=sha(report),
                operator_design=expected['seal'],operator_first_attempt=sha(SOURCE/'Design.json'),
                verifier=sha(HERE/'agreement.py'),periods=receipt,matched_all_fields=fields,
                matched_directly=fields-2,mutations_rejected=tests,
                scope='Reused the prior alternate precedence for two opening summary counts only. '
                      'All settings, quantities, classifications and outcomes agree directly. '
                      'Three hypothetical leader values ignore a failed budget test and remain excluded.')


if __name__=='__main__':
    print(store('agreement.json',verify()))
