"""Project the frozen independent records onto the lead's PIP-195/201 evidence fields."""
from collections import Counter
import csv
import io
import json
from fixed import (BASE, HOUR, HERE, LEFT, RIGHT, previous, evidence, orig, require,
                   read, digest, save, dump)


def comparisons(records, phase):
    live=records['scenarios']
    pairs=evidence.pairs
    size={k:pairs(q['Growth'],q['Flat']) for k,q in live.items()}
    role={k:pairs(live['Monthly'][k],live['Matched11'][k]) for k in previous.STAKES}
    timing={k:pairs(live['Matched11'][k],live['Role11'][k]) for k in previous.STAKES}
    all_change=pairs(live['Monthly']['Growth'],live['Role11']['Flat'])
    bridge=records['attribution']['against_flat11']
    require(bridge is not None and all_change['net']==bridge['total'],'decomposition')
    require(bridge['sizing']==size['Monthly']['net'] and bridge['roles']==role['Flat']['net']
            and bridge['timing']==timing['Flat']['net'],'attribution pieces')
    return dict(sizing=size,role_change=role,active_months=timing,
                monthly_growth_less_always_flat=all_change,bridge=bridge)


def gate(records, phase, cost):
    detail=records['attribution']
    differences={k.lower():v for k,v in detail['differences'].items()}
    failed=[k.lower() for k in detail['failed']]
    if cost=='lower' and phase in ('later','extension') and records['scenarios']['Monthly']['Growth']['summary']['sales']<100:
        failed.append('sales')
    unknown=[k.lower() for k in detail['unavailable']]
    return dict(differences=differences,failed=failed,unknown=unknown,
                passed=not (failed or unknown),sensitivity_only=cost=='lower')


def encode_choices(book, phase):
    full, scores={},[]
    for month,info in sorted(book['choices'].items()):
        full[month]=info['monthly'] or 0
        for number,vals in sorted(info['scores'].items(),key=lambda kv:int(kv[0])):
            role=int(number)
            status='positive' if vals['net']>0 else 'nonpositive' if vals['count'] else 'idle'
            require(not vals['excluded'],'incomplete historical role')
            stamp=vals['latest']
            scores.append(dict(group='majors',phase=phase,month=month,source_phase=info['source'],
                prior_month=info['prior'],role=role,chosen=int(role==info['monthly']),status=status,
                score=vals['net'],known_net=vals['net'],closed=vals['count'],pending=len(vals['pending']),
                boundary=len(vals['boundary']),earlier_opens=vals['from_earlier'],
                no_entry=len(vals['canceled']),gap=None,latest_known=stamp+HOUR if stamp else None))
    return full,scores


def present(book, phase, first, last):
    prefix='majors/'+phase
    choices,scores=encode_choices(book,phase)
    effects,control,tests={}, {}, {}
    accounts,lots,bars,monthly=[],[],[],[]
    for cost in ('standard','stress','lower'):
        source=book[cost]
        label=prefix+'/'+cost
        effects[label]=comparisons(source,phase)
        tests[label]=gate(source,phase,cost)
        monitor=source['sol']
        control[label]=dict(cash=8000000,sol_net=monitor['net'],sol_final=8000000+monitor['net'],
                            sol_gross=monitor['gross'],sol_costs=monitor['fees'],entry=book['first']+HOUR,
                            exit=book['exclusive']-HOUR,entry_price=first,exit_price=last,
                            symbol='SOLUSDT',stake=620000)
        for policy in previous.METHODS:
            for stake in previous.STAKES:
                account=source['scenarios'][policy][stake]
                identity=('majors',phase,policy,stake,cost)
                summary,orders,reviews,months=evidence.assemble(identity,account,book)
                accounts.append(summary)
                lots.extend(orders)
                bars.extend(reviews)
                monthly.extend(months)
    return dict(Accounts=accounts,Positions=lots,Reviews=bars,Months=monthly,
                Choices={prefix:choices},Scores=scores,Attribution=effects,
                Controls=control,Tests=tests)


def key(kind, row):
    labels = [row['group'],row['phase']]
    if kind=='Scores':
        return (*labels,row['month'],str(row['role']))
    labels.extend(row[k] for k in ('policy','sizing','cost'))
    if kind=='Months':
        return (*labels,row['month'])
    if kind in ('Positions','Reviews'):
        return (*labels,str(row['decision']))
    return tuple(labels)


def match(inputs, data, phase):
    counts={}
    group='majors/'+phase
    for kind,calculated in data.items():
        if kind in ('Positions','Reviews','Months','Scores'):
            primary=csv.DictReader(io.StringIO(inputs[kind+'.csv'].decode('utf-8-sig')))
            expected={key(kind,row):{k:'' if v is None else str(v) for k,v in row.items()}
                      for row in calculated}
        elif kind=='Accounts':
            primary=json.loads(inputs['Accounts.json'])
            expected={key(kind,row):row for row in calculated}
        else:
            primary=json.loads(inputs[kind+'.json'])
            if kind=='Tests':
                primary=primary['tested']
            subset={k:v for k,v in primary.items() if k==group or k.startswith(group+'/')}
            require(subset==calculated,kind+' disagreement')
            counts[kind]=sum(map(len,calculated.values())) if kind=='Choices' else len(calculated)
            continue
        require(len(expected)==len(calculated),'duplicate '+kind+' record')
        for row in primary:
            if (row['group'],row['phase'])!=('majors',phase):
                require(phase!='extension','unrelated extension record')
                continue
            ident=key(kind,row)
            require(ident in expected,(kind,'extra primary row',ident))
            value=expected.pop(ident)
            require(row==value,(kind,ident,[k for k in row.keys()|value.keys() if row.get(k)!=value.get(k)]))
        require(not expected,kind+' missing primary records')
        counts[kind]=len(calculated)
    return counts


def prior_files(receipt):
    historically_needed=['Accounts.json','Scores.csv','Reviews.csv','Months.csv','Positions.csv',
                         'Choices.json','Tests.json','Attribution.json','Controls.json']
    return {name:read(BASE.parent/name,receipt['files'][name]) for name in historically_needed}


def new_match(projected, calendar, lead_sha):
    references=json.loads(read(HERE.parent/'Computed.json',lead_sha))
    raw={name:read(HERE.parent/name,references['files'][name]) for name in (
         'Accounts.json','Scores.csv','Reviews.csv','Months.csv','Positions.csv',
         'Choices.json','Tests.json','Attribution.json','Controls.json')}
    counts=match(raw,projected,'extension')
    dated=read(HERE.parent/'Calendars.json',calendar)
    return counts,json.loads(dated)['calendars']
