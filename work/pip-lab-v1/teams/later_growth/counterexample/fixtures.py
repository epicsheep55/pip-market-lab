"""Negative controls on invented data, separate from the observed results."""
from accounts import *
from features import pick

def fixture_checks():
    results=[]
    def check(case,ok):
        need(ok,'fixture '+case)
        results.append(case)
    def assert_invalid(case,func,*args):
        try:
            func(*args)
        except ValueError:
            check(case,True)
        else:
            check(case,False)
    a=ts('2026-03')
    b=ts('2026-04')
    c=ts('2026-05')
    s=SYMS[0]
    book={i:[] for i in ROLES}
    def event(decision,sold,kind,net=None,ratio=None):
        return dict(decision=decision,entry=decision+H,observed=sold,kind=kind,symbol=s,
                    net=net,ratio=ratio,native=620000)
    check('all idle',rank(book,b)[0]==0)
    book[1]=[event(a-6*H,a+19*H,'time',3)]
    book[2]=[event(b-18*H,b-2*H,'stop',3)]
    book[3]=[event(b-6*H,b-H,'stop',500)]
    book[4]=[event(b-6*H,b,'stop',501)]
    book[5]=[event(b-6*H,b+H,'unpriced')]
    book[6]=[event(a,a+H,'no_entry')]
    w,stats=rank(book,b)
    check('lower role wins exact positive tie',w==1)
    check('earlier opening credited to settlement month',stats[1]['earlier_opens']==1)
    check('hour ending one hour early admitted',stats[2]['latest_known']==b-H)
    check('boundary permanently dropped from both months',stats[3]['boundary']==1 and
          stats[3]['closed']==tally(book[3],c)['closed']==0)
    check('decision-hour sale belongs to next month',stats[4]['pending']==1 and tally(book[4],c)['score']==501)
    check('future gap hidden until observed',stats[5]['score']==0 and tally(book[5],c)['score'] is None)
    check('cancellation idle',stats[6]['no_entry']==1 and stats[6]['closed']==0)
    check('62 cent ticket on 8 dollars',finance(START,START,'Growth',3100)==(620000,'bought'))
    check('one microdollar loss lowers ticket',finance(START-1,START-1,'Growth',3100)==(610000,'bought'))
    check('no 82 cent cap',finance(12_000_000,12_000_000,'Growth',3100)==(930000,'bought'))
    check('minimum stops resizing',finance(5_400_000,5_400_000,'Growth',3100)==(410000,'minimum'))
    check('cash includes exit fee',finance(START,626199,'Flat',3100)==(620000,'limit'))
    check('exact fee-inclusive cap',finance(6262000,626200,'Flat',3100)==(620000,'bought'))
    check('10 percent cap even with cash',finance(6261999,626200,'Flat',3100)==(620000,'limit'))
    check('stress fixed fees',finance(6262000,626200,'Flat',6200)==(620000,'limit'))
    check('binary64 net order',debit_credit(620000,1.,'standard')==(617522,0,-8678))
    check('stress strictly less than standard strictly less than thin',
           debit_credit(620000,1.,'stress')[-1]<-8678<debit_credit(620000,1.,'lower')[-1])
    f=[.1,.1,.1,.1,.1,.01,1.5,.56,.003,.67,.03,1.,.2,-.1,100.]
    check('tie favors first symbol',pick([f]*7,25)[11]==s)
    check('fewer than four symbols is silent',not any(pick([f]*3+[None]*4,25).values()))
    def always(tape,mood,t):
        choice=dict.fromkeys(ROLES)
        choice[1]=s
        return choice
    def make(changes):
        bars={t:(100.,102.,98.,101.) for t in range(a,a+60*H,H)}
        for t,value in changes.items():
            if value is None:
                del bars[a+t*H]
            else:
                bars[a+t*H]=value
        return stream({s:bars},{},a,a+60*H,choose_signal=always)
    case=make({6:(75.,102.,73.,101.)})
    e=case[0][1][0]
    check('gap through stop priced at worse open',e['kind']=='stop' and e['ratio']==.75)
    check('no same-hour native reuse',case[0][1][1]['decision']==a+12*H)
    case=make({1:(100.,101.,85.,96.)})
    check('stop on entry hour at threshold',case[0][1][0]['ratio']==.85 and case[0][1][0]['observed']==a+H)
    case=make({25:(89.,100.,65.,98.)})
    check('horizon open before low',case[0][1][0]['ratio']==.89 and case[0][1][0]['kind']=='time')
    check('native overlap precedes terminal test',case[1][1]['window_end']==0 and
          all(t+25*H<a+60*H for t,i,sym,v in case[3]))
    late=stream({s:{}},{},a,a+24*H,choose_signal=always)
    check('all four terminal signals refused before pricing',late[1][1]['window_end']==4 and not late[3])
    case=make({1:None,8:None})
    check('missing entry cancels, later gap freezes',[(e['kind'],e['observed']) for e in case[0][1]]
          ==[('no_entry',a+H),('unpriced',a+8*H)] and case[1][1]['unreviewed']>0)
    case=make({25:None})
    check('missing exit remains unpriced',case[0][1][0]['kind']=='unpriced' and case[0][1][0]['net'] is None)
    book={i:[] for i in ROLES}
    book[10]=[event(b-6*H,b,'stop',-1,.85)]
    book[11]=[event(b,b+25*H,'time',10,1.02),event(b+30*H,b+55*H,'time',8,1.03)]
    def play(i):
        table,gaps=opportunity_table(book)
        return run_account('fixture',{'2026-03':10,'2026-04':i},table,gaps,'Monthly','Growth','standard')
    summary,orders,trail=play(11)
    check('cross-month entry role preserved',summary['cross_month_sales']==1 and summary['months'][0]['carried_role']==10)
    check('decision-hour sale cannot fund new role',summary['actions']['overlap']==1 and orders[1]['decision']==b+30*H)
    check('no hidden monthly reset',orders[1]['stake']<620000 and orders[1]['settled_before']==orders[0]['settled_after'])
    table,gaps=opportunity_table(book)
    check('optimistic interval bound excludes equal-time reuse',
          ceiling(table,{'2026-03':10,'2026-04':11})['max_sales']==2)
    summary,orders,trail=play(0)
    check('cash does not liquidate carry',summary['sales']==1 and orders[0]['observed']==b and
          summary['months'][1]['sales']==1 and summary['months'][1]['purchases']==0)
    book[10]=[event(b-6*H,b,'unpriced')]
    summary,orders,trail=play(0)
    check('missing purchased holding does not become cash',summary['missing']==1 and summary['net'] is None and
          summary['available']==START-623100 and summary['booked']==0 and summary['outside_after_reserve']==START-626200)
    book[10]=[]
    book[11]=[event(a,a+5*H,'unpriced')]
    summary,orders,trail=play(11)
    check('unavailable schedule distinct from open loss',summary['source_censored']==1 and not summary['missing'] and
          summary['net'] is None and summary['available']==START)
    # Archive checks use an old July sample only.
    sym=SYMS[0]
    archive=LAB.parent/'pip-leap/architecture/archive'
    name=check_name(sym,'2026-07')
    blob=read(archive/name)
    side=read(archive/(name+'.CHECKSUM'))
    meta=dict(file=name,symbol=sym,month='2026-07',hours=744,bars=744,inactive=0,
              sha256=digest(blob),checksum_sha256=digest(side))
    assert_invalid('mismatched checksum',decode,meta,blob,side+b'x')
    assert_invalid('inactive archive',decode,dict(meta,inactive=1),blob,side)
    assert_invalid('incomplete archive',decode,dict(meta,hours=743),blob,side)
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        rows=z.read(name[:-4]+'.csv').decode('ascii').splitlines()
    def tamper(case,column,value):
        fields=rows[0].split(',')
        fields[column]=value
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
            z.writestr(name[:-4]+'.csv','\n'.join([','.join(fields)]+rows[1:]))
        data=buf.getvalue()
        receipt=(digest(data)+'  '+name+'\n').encode()
        manifest=dict(meta,sha256=digest(data),checksum_sha256=digest(receipt))
        assert_invalid(case,decode,manifest,data,receipt)
    tamper('altered clock with matching local receipt',0,'123')
    tamper('zero open with matching local receipt',1,'0')
    tamper('zero volume with matching local receipt',5,'0')
    tamper('nonfinite taker flow with matching local receipt',10,'NaN')
    return results
