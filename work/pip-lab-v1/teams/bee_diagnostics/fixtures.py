"""Small synthetic sign and timing counterexamples, independent of any market observation."""
import diagnose as d


def test():
    dates=[0,2,4,6,8]
    # Three earlier closed lots, one open decision and a future decision. Width shortened to 3.
    prefix=[(1,-2,-4),(3,6,2),(5,1,-2)]
    positive=prefix+[(7,6,2),(9,0,-3)]
    negative=prefix+[(7,-4,-7),(9,0,-3)]
    plus=d.asof(dates,positive,3)
    minus=d.asof(dates,negative,3)
    assert plus[:4]==minus[:4]==[None,None,None,[2,1,-4]]
    assert plus[4]==[3,2,2] and minus[4]==[2,1,-7]
    assert d.check_prefixes(dates,positive,plus,3)==5
    assert d.check_prefixes(dates,negative,minus,3)==5
    wrong=lambda rows:sum(t[2]>0 for t in rows[1:4])
    assert (wrong(positive),wrong(negative))==(2,1)
    same_hour=d.asof([6,7],[(1,-2,-4),(3,6,2),(6,1,-2)],3)
    assert same_hour==[None,[2,1,-4]]
    h=d.History(3)
    for i,v in enumerate([-10,-1,0,-1,-1,-1,5],1):
        h.post(i,v+1,v)
    assert h.longest==3
    try:
        h.reading(7)
    except ValueError:
        pass
    else:
        raise AssertionError('accepted same-hour sale')
    # Two winning lots and one loss can produce a loss overall.
    examples=[(1,6,2),(2,6,2),(3,-10,-14)]
    partial=d.profile(examples,True,[None,None,None,[2,2,-10]],1,3)
    assert partial['gross_sum'] is partial['net_sum'] is None and partial['net_closed']==-10
    assert partial['net_majority_nonpositive']==1 and partial['closed']==3
    equal=[(i,2 if i<26 else 0,1 if i<26 else 0) for i in range(52)]
    tied=d.profile(equal,False,[[26,26,26]],0)
    assert tied['net_tie']==1 and tied['net_majority']==0 and tied['net_zero']==26
    assert tied['gross_zero']==26 and tied['net_positive_without_majority']==1
    return dict(scope='synthetic only',window=3,decision_hour=6,
        prior_net_changes=[-4,2,-2],fourth_outcomes=[2,-7],
        incorrect_current_inclusive_number_of_net_wins=[wrong(positive),wrong(negative)],
        prior_only_number_of_net_wins=[plus[3][1],minus[3][1]],
        prior_only_price_wins=[plus[3][0],minus[3][0]],
        prior_only_net_sum=plus[3][2],same_hour_excluded=True,
        equal_wins_26_of_52_are_not_a_majority=True,zero_breaks_loss_run=True,
        positive_majority_can_lose=True,unresolved_terminal_total_is_null=True)
