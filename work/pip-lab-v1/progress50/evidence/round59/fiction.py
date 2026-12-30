"""Only anonymous, invented markers for exercising a rule. No records are ingested."""
from copy import deepcopy

def example():
    row=dict(i=0,asset=1,pool=2,scan=920,market=910,migration=910,verified=True,
             venue='pumpswap',same_asset=True,same_pool=True,covered=True,
             migration_yes=True,rug_yes=True,macro_yes=False,veto=True)
    later=dict(row,i=1,scan=1000,macro_yes=True,veto=False)
    market=dict(rows=[row,later],selected=1,original_order=True)
    buy=dict(side='buy',asset=1,pool=2,request=940,received=941,expiry=None,
             units_in=500000,minimum=993,route=True,bps=74,impact_ppm=10000)
    sale=dict(buy,side='sale',request=952,received=953,units_in=993,minimum=486374)
    pair=dict(scan_i=1,profile='watch74',buy=buy,sale=sale)
    costs=dict(buy=deepcopy(buy),sale=deepcopy(sale),principal=500000,
               entry={'network':500,'priority':100,'setup':0,'other':0},
               exit={'network':500,'priority':100,'setup':0,'other':0},
               rent=1000,refund_assumed=0,debit=501600,net_recovery=485174)
    return dict(mode='fictional',review=1000,market=market,pair=pair,costs=costs)
