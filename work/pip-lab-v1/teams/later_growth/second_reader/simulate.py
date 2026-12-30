"""One extension clock. Prior reports influence choices but never fund positions."""
from fixed import HOUR, DAY, LEFT, RIGHT, orig, previous, require


def choices(phase, older_phase, before, current, months):
    output={}
    for j,month in enumerate(months):
        cutoff=orig.start(month)
        source=current if j else before
        prior=orig.ym(cutoff-1)
        first=orig.start(prior)
        scores={}
        for role in orig.ROLES:
            known, pending, excluded, no_order, boundary=[],[],[],[],[]
            for when,item in source[role].items():
                if when>=cutoff:
                    continue
                timestamp=item['final']
                received=timestamp+HOUR
                if received>=cutoff:
                    pending.append(when)
                    if received==cutoff:
                        boundary.append(when)
                elif item['event']=='unpriced':
                    excluded.append(timestamp)
                elif first<=timestamp:
                    if item['event']=='no_entry':
                        no_order.append(timestamp)
                    else:
                        known.append(item)
            scores[role]=dict(count=len(known), net=sum(v['original_net'] for v in known),
                              excluded=bool(excluded), gaps=excluded,
                              latest=max((v['final'] for v in known),default=None),
                              first=min((v['final'] for v in known),default=None),
                              from_earlier=sum(v['decision']<first for v in known),
                              pending=pending, boundary=boundary, canceled=no_order,
                              settlements=[r['decision'] for r in known])
        valid=[role for role in orig.ROLES if not scores[role]['excluded'] and scores[role]['net']>0]
        winner=max(valid,key=lambda r:scores[r]['net'],default=None)
        output[month]=dict(prior=prior,source=phase if j else older_phase,monthly=winner,scores=scores)
    return output


def replay(protocol, market, before, current, phase, older_phase, a, b):
    months=sorted({orig.ym(d) for d in range(a,b,DAY)})
    require(a==orig.start(months[0]) and orig.ym(b)!=months[-1],'partial month')
    roles=choices(phase,older_phase,before,current,months)
    schedule={('majors',phase,i):rows for i,rows in current.items()}
    data=dict(choices=roles,first=a,exclusive=b)
    for case in protocol['scenarios']:
        profile, rate, fee=case
        start=market['SOLUSDT'][a+HOUR][0]
        finish=market['SOLUSDT'][b-HOUR][0]
        require(start>0 and finish>0,'unavailable SOL control')
        sol=previous.cashflow(620000,rate,finish/start,fee)
        experiments={}
        for method in previous.METHODS:
            picks=previous.roles_for(roles,method)
            eligible,terminated=previous.schedule(schedule,'majors',phase,picks,b)
            require(not terminated,'gap on complete market')
            experiments[method]={size:previous.summarize(picks,eligible,size,case,b,terminated)
                                 for size in previous.STAKES}
        test_phase='later' if phase=='extension' else phase
        tests=previous.outcome(experiments,test_phase,profile,sol['net'])
        data[profile]=dict(scenarios=experiments,sol=sol,cash=orig.CASH,attribution=tests)
    return data


def history_cases(protocol, market, stages):
    cases={}
    bounds=list(map(orig.start,protocol['periods']['majors']))
    for i,phase in enumerate(orig.PERIODS[1:],1):
        older=orig.PERIODS[i-1]
        cases[phase]=replay(protocol,market,stages[older],stages[phase],phase,older,bounds[i],bounds[i+1])
    return cases


def extension(protocol, market, previous_history, current):
    return replay(protocol,market,previous_history,current,'extension','later',LEFT,RIGHT)
