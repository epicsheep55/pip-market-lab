"""PIP-30/31. Independent month-by-month ranking and leakage tests."""
from rehearsals import *

def complete(s):
    return None if None in s else sum(s)
def stats_for(months,opens,ends):
    assert len(months)==6 and [(v['start'],v['end']) for v in months]==list(zip(opens,ends))
    assert all(utc(x['start'])<utc(x['end'])<=utc(ends[-1]) for x in months)
    samples=[x['values']['standard'] for x in months]
    net=complete([x['net'] for x in samples])
    stress=complete([x['values']['stress']['net'] for x in months])
    matched=complete([x['hold_sol'] for x in samples])
    return {'n':sum(x['n'] for x in samples),'net':net,'stress':stress,'sol':matched,
            'winning':sum((x['net'] or 0)>0 for x in samples),
            'omitted':net-max(x['best'] for x in samples) if net is not None else None,
            'latest':samples[-1]['net']}

def passes(v):
    active=v['net'] is not None and v['n']>0
    plus=active and v['net']>0
    resilient=plus and v['winning']>=3 and v['omitted']>0 and (v['stress'] or 0)>0
    proof=resilient and v['n']>=100 and v['sol'] is not None and v['net']>v['sol']
    return [active,plus,resilient,proof]
def choose(ranks,previous,group):
    pooled=[[],[],[],[]]
    for arm in arms:
        for tier,meet in enumerate(passes(ranks[arm])):
            if meet: pooled[tier].append(arm)
    def top(items):
        return max(items,key=lambda k:(ranks[k]['net'],-k),default=None)
    banned=previous if previous and (ranks[previous]['latest'] or 0)<0 else None
    chosen={'cash':None,'fixed':10,'retire':top([k for k in pooled[1] if k!=banned])}
    chosen.update(zip(('leader','positive','resilient','proof'),map(top,pooled)))
    if group=='majors': chosen['exclude']=13
    return chosen,banned,pooled

def guard_tests(group,history,saved):
    # Only this differential test imports the original selector. The replay
    # above and all original rehearsal reconstruction do not call it.
    sys.path.insert(0,str(ROUND))
    import logic
    assert Path(logic.__file__).resolve()==ROUND/'logic.py'
    dates=calendar(group)
    assert logic.cal(group)==dates
    stats=Counter()
    for pos in range(6,len(dates)-1):
        # The as-of run receives no future rows, lower costs, price arrays,
        # picks, portfolio results, or extra columns.
        limited={}
        for i in arms:
            start=[]
            for line in history[i][:pos]:
                s=line['values']['standard']
                start.append({'start':line['start'],'end':line['end'],'values':{
                    'standard':{k:s[k] for k in ('net','best','n','hold_sol')},
                    'stress':{'net':line['values']['stress']['net']}}})
            limited[i]={'history':start}
        with patch.object(logic,'cal',return_value=dates[:pos+2]):
            actual=logic.choices(group,limited)
            assert json.loads(encode(actual))==saved[:pos-5],(group,dates[pos])
        stats['past_only_prefix_replays']+=1
        # Also rerun the complete calendar, corrupting every current and future
        # row. Only the already-due decisions are compared.
        changed={}
        for i in arms:
            seq=copy.deepcopy(history[i])
            for month in seq[pos:]:
                for fee in terms:
                    row=month['values'][fee]
                    row.update(net=10**10*i,n=10**6,best=0,hold_sol=-10**7)
            changed[i]={'history':seq}
        altered=logic.choices(group,changed)
        assert json.loads(encode(altered[:pos-5]))==saved[:pos-5]
        stats['current_and_future_mutations']+=1
        if pos+1<len(dates)-1:
            assert altered[pos-5]['rank']!=actual[-1]['rank']
            assert json.loads(encode(altered[pos-5]))!=saved[pos-5]
            stats['subsequent_rank_positive_controls']+=1
    # Independently challenge the frozen function on every candidate/date
    # with an unpriced sale, zero trades or short history.
    for q in saved:
        rank={int(k):v for k,v in q['rank'].items()}
        for i in arms:
            for kind in ('gap','empty'):
                probe=copy.deepcopy(rank)
                probe[i].update(n=101 if kind=='gap' else 0,net=None if kind=='gap' else 10000000,
                                stress=9999999,winning=6,omitted=9999999,sol=0,latest=10)
                variant,_=logic.selects(probe,None)
                assert all(variant[z]!=i for z in ('leader','positive','retire','resilient','proof'))
                stats['synthetic_'+kind+'_exclusions']+=1
    pristine={i:dict(n=100,net=1,stress=1,sol=0,omitted=1,winning=3,latest=0) for i in arms}
    for condition,update,key in [('equal scores',{},'leader'),('negative latest',{'latest':-1},'retire'),
          ('strict stress',{'stress':0},'resilient'),('omitted zero',{'omitted':0},'resilient'),
          ('two wins',{'winning':2},'resilient'),('99 trades',{'n':99},'proof'),
          ('sol tie',{'sol':1},'proof'),('stress gap',{'stress':None},'resilient'),
          ('unpriced latest',{'latest':None},'retire')]:
        probe=copy.deepcopy(pristine)
        probe[1].update(update)
        result,blocked=logic.selects(probe,1)
        assert result[key]==(1 if condition in ('equal scores','unpriced latest') else 2)
        assert blocked==(1 if condition=='negative latest' else None)
        stats['synthetic_threshold_checks']+=1
    return dict(stats)
def dated_results(group,book,packet,tab,ranks_table,disprovals,bans):
    dates=calendar(group)
    prior_choice=None
    prior_block=None
    seen=[]
    counts=Counter()
    report_by_key={}
    for v in packet['portfolios']:
        if v['division']=='no_split' and v['scenario']=='standard':
            report_by_key[v['policy']]={t['month']:t for t in v['reports']}
    for pos in range(6,len(dates)-1):
        at=dates[pos]
        # Only the six keys ending before the evaluation month are available.
        past={i:book[i][pos-6:pos] for i in arms}
        ranks={i:stats_for(past[i],dates[pos-6:pos],dates[pos-5:pos+1]) for i in arms}
        decision,blocked,pool=choose(ranks,prior_choice,group)
        expected={'asof':at,'earliest':dates[pos-6],'end':dates[pos+1],'rank':ranks,'decision':decision,'blocked':blocked}
        saved=packet['months'][pos-6]
        assert json.loads(encode(expected))==saved,(group,at)
        absent=[]
        no_data=[]
        reduced=[]
        for i in arms:
            standard=[r['values']['standard'] for r in past[i]]
            gap=[row['start'] for row in past[i] if row['values']['standard']['net'] is None]
            zero=[row['start'] for row in past[i] if row['values']['standard']['n']==0]
            if gap:
                absent.append(i)
                assert i not in pool[0]
                assert all(decision[k]!=i for k in ('leader','positive','resilient','proof','retire'))
                disprovals.append({'basket':group,'month':at,'arm':i,'unresolved_months':' '.join(gap),
                                    'closed_before_gaps_do_not_qualify':ranks[i]['n']})
            if ranks[i]['n']==0: no_data.append(i)
            if zero: counts['candidate_windows_with_any_zero_trade_month']+=1
            if not zero and i in pool[0]: reduced.append(i)
            if i in pool[2]:
                counts['resilient_candidate_windows']+=1
                if ranks[i]['n']<100: counts['resilient_below_100']+=1
            if i in pool[0] and ranks[i]['n']>=100: counts['complete_with_100']+=1
            if i in pool[1] and ranks[i]['n']>=100: counts['positive_with_100']+=1
            ranks_table.append(dict(basket=group,month=at,arm=i,**ranks[i],gap_months=' '.join(gap),empty_months=' '.join(zero),
                eligible=int(i in pool[0]),positive=int(i in pool[1]),resilient=int(i in pool[2]),proof=int(i in pool[3]),ban=int(i==blocked)))
            assert len(standard)==6
        # This stricter interpretation is a post-hoc diagnostic, not a replacement criterion.
        alternate=max(reduced,key=lambda k:(ranks[k]['net'],-k),default=None)
        if alternate!=decision['leader']: counts['sensitivity_leader_needs_all_months_active']+=1
        altpos=alternate if alternate is not None and ranks[alternate]['net']>0 else None
        if altpos!=decision['positive']: counts['sensitivity_positive_needs_all_months_active']+=1
        if prior_block:
            assert prior_block!=blocked
            counts['observed_ban_expiry']+=1
            if prior_block in pool[1]: counts['eligible_again_next_date']+=1
            if decision['retire']==prior_block: counts['reselected_next_date']+=1
        retire=report_by_key['retire'].get(at)
        positive=report_by_key['positive'].get(at)
        gap_return=None
        if retire and positive and retire['net'] is not None and positive['net'] is not None:
            gap_return=retire['net']-positive['net']
        if blocked:
            assert prior_choice==blocked and ranks[blocked]['latest']<0 and blocked!=decision['retire']
            counts['one_month_bans']+=1
            counts['bans_that_changed_the_pick']+=decision['retire']!=decision['positive']
            bans.append({'basket':group,'month':at,'banned_rule':blocked,'loss_in_prior_standard_rehearsal':ranks[blocked]['latest'],
                         'would_select':decision['positive'],'selected_instead':decision['retire'],
                         'retire_minus_positive':gap_return,'next_evaluation':dates[pos+1] if pos+1<len(dates)-1 else None,
                         'reselected_next':None if pos+1>=len(dates)-1 else packet['months'][pos-5]['decision']['retire']==blocked})
        if retire is None: counts['schedule_only_after_halt']+=1
        counts['rules_with_pricing_gaps']+=len(absent)
        counts['rules_with_zero_six_month_closes']+=len(no_data)
        counts['dates_with_gap_rejections']+=bool(absent)
        counts['date_checks']+=1
        counts['candidate_dates']+=12
        counts['decisions_checked']+=len(decision)
        counts['evaluations_with_proof']+=decision['proof'] is not None
        record=dict(basket=group,asof=at,training_start=dates[pos-6],training_end_exclusive=at,
                    last_rehearsal=dates[pos-1],filtered_for_gaps=' '.join(map(str,absent)),
                    no_closed_trades=' '.join(map(str,no_data)),positive_candidates=len(pool[1]),resilient_candidates=len(pool[2]),
                    cash=decision['cash'],fixed=decision['fixed'],leader=decision['leader'],positive=decision['positive'],
                    resilient=decision['resilient'],proof=decision['proof'],retire=decision['retire'],exclude=decision.get('exclude'),
                    previous_retire_pick=prior_choice,blocked=blocked,returned_to_pool=prior_block,
                    prior_block_positive=prior_block in pool[1] if prior_block else None,
                    retire_account_status='halted before date' if retire is None else 'unresolved this month' if retire['net'] is None else 'closed' if retire['closes'] else 'cash',
                    retire_net=retire['net'] if retire else None,retire_minus_positive=gap_return,
                    posthoc_active_every_month_leader=alternate,posthoc_active_every_month_positive=altpos)
        tab.append(record)
        seen.append(expected)
        prior_choice,prior_block=decision['retire'],blocked
    assert len(seen)==len(packet['months'])
    return dict(counts),seen

