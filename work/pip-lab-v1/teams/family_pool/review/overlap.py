"""Post-score novelty and exposure comparison. No additional archive price reads."""
from pathlib import Path
from datetime import UTC,datetime
from collections import Counter
import hashlib,json,sys

HERE=Path(__file__).resolve().parent

def check(ok,reason):
    if not ok: raise ValueError(reason)
def load(p,pin=None):
    contents=p.read_bytes()
    if pin:
        check(hashlib.sha256(contents).hexdigest()==pin,'changed '+p.name)
    return json.loads(contents)

def receipt(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def check_stats():
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and
          sys.version_info[:2]==(3,12),'isolated Python 3.12')
    lead=load(HERE.parent/'Receipt.json','12359fe84eb814d8991d03db42a0965c5d1f68ccfe746650865e44e8e04bec06')
    check(lead['seal']=='75e5784e3aca3c3f8e2e760134785c13cd9e3ae1e7fd464ad7f2c6e2b7d9f7f4','lead seal')
    comparison=load(HERE/'Agreement.json')['bound']
    for name,pair in comparison['match'].items():
        check(pair['lead']==lead['hashes'][name],'receipt coverage')
    check(lead['hashes']['Overlap.json']=='9764d66e17be9259f84edfe62b584e31d089830f6e45a45c5783cf517dbccf96',
          'overlap hash')
    observed=load(HERE.parent/'Overlap.json',lead['hashes']['Overlap.json'])
    post=load(HERE/'Postscore.json')['bound']
    past=load(HERE.parents[1]/'week_reference'/'Screen.json',post['calendar'])
    ours=load(HERE/'Receipt.json',post['receipt'])['bound']['results']
    active=load(HERE/'Accounts.json',ours['Accounts.json'])
    stats=load(HERE/'Diagnostics.json',ours['Diagnostics.json'])
    matched=Counter()
    check(len(observed)==8,'comparison count')
    for key,row in observed.items():
        group,phase,cost=key.split('|')
        old=[e for i in range(1,13) for e in past[f'{group}|{i}|{phase}']['events']]
        original={(e[0],e[1]) for e in old}
        clock={t for t,_ in original}
        check((len(old),len(original),len(clock))==
              (row['original_starts'],row['prior_union'],row['prior_clock']),'prior counts')
        matched['original_inventories']+=1
        keys=[key+'|'+kind for kind in ('family','raw')]
        paths=[active[k] for k in keys]
        complete=[not x['unresolved'] and x['bought']==len(x['positions']) for x in paths]
        starts=[{(p[0],p[1]):p for p in x['positions'] if p[3] not in ('no_entry','frozen_pending')}
                for x in paths]
        diff=Counter()
        for j,kind in enumerate(('family','raw')):
            label=keys[j]
            record=starts[j]
            common=record.keys()&starts[1-j].keys()
            unique=record.keys()-common
            novel=record.keys()-original
            names=row[kind]
            evidence=post['stats'][label]
            other_clock={t for t,_ in starts[1-j]}
            tests=dict(starts=len(record),absent_from_union=len(novel),
                       against_each=[evidence['absent_by_rule'][str(k)] for k in range(1,13)],
                       fresh_time=sum(d not in clock for d,_ in novel),
                       old_time_new_symbol=sum(d in clock for d,_ in novel),
                       never_nominated=evidence['not_nominated'],
                       new_relative_to_both=len(novel&unique),
                       other_coin_same_time=sum(d in other_clock for d,_ in unique))
            for field,value in tests.items():
                check(names[field]==value,key+' '+kind+' '+field)
            matched['novelty_records']+=1
            group_stats=stats[group+'|'+phase]['raw_movement'][label]
            for category,subset,eligible in [('common',common,all(complete)),
                                            ('unique_to_policy',unique,all(complete)),
                                            ('new_relative_to_union',novel,complete[j])]:
                section=names[category]
                check(section['starts']==len(subset) and
                      section['sold']==sum(record[k][5] is not None for k in subset),label+' '+category+' counts')
                if not eligible:
                    check(all(section[k] is None for k in ('principal','gross','net','cost')),
                          'unknown amount shown')
                else:
                    check(section['principal']==sum(record[k][2] for k in subset) and
                          section['net']==sum(record[k][5] for k in subset),label+' '+category+' net')
                    check(section['gross']-section['cost']==section['net'],'cost identity')
                matched['partitions']+=1
            if all(complete):
                for col,out in [('gross','gross'),('cost','friction')]:
                    check(names['common'][col]+names['unique_to_policy'][col]==group_stats[out],
                          'independent price and cost totals')
                part=dict(closed_cost=group_stats['friction'],closed_gross=group_stats['gross'],
                          closed_net=paths[j]['net'],closed_fixed=paths[j]['fees'],sales=len(record),
                          turnover_in=sum(r[2] for r in record.values()),risk_principal_hours=0,slots_hours=0)
                for d,_,stake,kind_,elapsed,_ in record.values():
                    slots=(elapsed-d)//3600-1+int(kind_=='stop')
                    part['slots_hours']+=slots
                    part['risk_principal_hours']+=stake*slots
                for col,v in part.items(): diff[col]+=(1-2*j)*v
        check(row['difference']==(dict(diff) if all(complete) else None),'gross and exposure difference '+key)
        matched['difference_rows']+=1
    result=dict(original=post['calendar'],lead=lead['hashes']['Overlap.json'],method=receipt(Path(__file__)),
                independent=receipt(HERE/'Postscore.json'),counts=dict(matched),
                scope='All start counts, sales, net and principal by subset, aggregate gross and costs, exposure. '
                      'Subset gross and cost splits checked by accounting identities only.')
    destination=HERE/'Overlap-check.json'
    if not destination.exists():
        with destination.open('x',encoding='ascii',newline='\n') as fp:
            json.dump(dict(utc=datetime.now(UTC).isoformat(),bound=result),fp,sort_keys=True,indent=2)
            fp.write('\n')
    check(load(destination)['bound']==result,'changed proof')
    print(receipt(destination),dict(matched))
if __name__=='__main__':
    check_stats()
