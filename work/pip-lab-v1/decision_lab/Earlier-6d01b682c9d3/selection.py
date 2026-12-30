"""A common, complete-calendar comparison of independent retrospective studies."""
from decimal import Decimal
from itertools import accumulate
from readouts import data, require, single, copyrow

PINS={
 'week_reference':('Tracks.csv','726c7a9f0c818e331e69d2a9978756088a30b3e2a09a1701768a290ad76c1090'),
 'five_memory':('Comparison.csv','1abe7f168c1c81fa2c1417a0702db12d9268d2245932bd6ee5afcc78a31ea8c2'),
 'skip_ceiling':('Bounds.json','1cbaa465472634f58b0d3d28650688bc5a467cef17833cc52d89588eb4557a87'),
 'turnover_question':('Effects.json','cef8751ae0e2c626cd4e70d6ee22bc53182ac7302afe16b1790c992f8f395f37'),
}

def study(folder):
    name,stamp=PINS[folder]
    return data('teams/'+folder,name,{name:stamp})

def units(s):
    u=Decimal(s)*1_000_000
    require(u.is_finite() and u==int(u),'cash units')
    return int(u)

def ceiling(src, column):
    side=src['standard' if column==5 else 'higher']
    ordered=sorted((r[column] for r in src['rows']), reverse=True)
    running=list(accumulate(ordered))
    feasible=[i for i,v in enumerate(running,1) if v>0]
    maximum=max(feasible,default=0)
    best=max(running[99:],default=None)
    n=running.index(best,99)+1 if best is not None else None
    require(sum(ordered)==side['all_net'] and len(ordered)==src['closed'],'bound history')
    require(side['maximum_profitable_count']==maximum and side['best_net']==best and side['best_count']==n,'bound')
    require(side['without_best']==(None if n is None else best-max(0,ordered[0])),'best')
    return {'max':maximum,'best':best,'count':n}

def selection():
    week=study('week_reference')
    five=study('five_memory')
    ceiling_rows=study('skip_ceiling')
    turnover=study('turnover_question')['pairs']
    require(len(week)==len(five)==len(ceiling_rows)==48 and len(turnover)==8,'coverage')
    names=[single(week,id=str(i),group='majors',period='later')['rule'] for i in range(1,13)]
    out={}
    for basket in ('majors','solana'):
        for period in ('validation','later'):
            for i,label in enumerate(names,1):
                key=f'{basket}|{i}|{period}'
                a=single(week,id=str(i),group=basket,period=period)
                b=single(five,rule=f'{i:02d}',basket=basket,period=period)
                c=ceiling_rows[key]
                require(a['rule']==b['name']==label and label.isascii() and label.replace(' ','').isalnum(),key)
                require(int(a['original_sales'])==int(b['baseline_closes'])==c['closed'],key+' count')
                require(int(a['original_canceled'])==int(b['canceled_opens'])==c['canceled'],key+' missed')
                require(int(a['original_unresolved'])==int(b['unknown_exits'])==c['unresolved'],key+' unresolved')
                sol=units(a['sol_net_usd'])
                require(sol==int(b['sol_net']),key+' hold')
                require(a['final_pass']==b['fully_qualified']=='False','review status')
                row=out[key]=dict(n=c['closed'],canceled=c['canceled'],gap=c['unresolved'],sol=sol)
                require((a['comparison_complete']=='True')==(c['status']=='COMPLETE')==(c['first_gap'] is None),key+' status')
                require((b['comparable']=='True')==(not c['unresolved']),key+' memory status')
                if c['first_gap'] is not None:
                    require(c['higher'] is c['standard'] is None and c['unresolved']+c['canceled']==1,'gap treatment')
                    continue
                net=units(a['original_net_usd'])
                require(net==int(b['baseline_prefix_net'])==c['standard']['all_net'],key+' net')
                require(a['standard_status']==a['stress_status']=='priced' and b['stress_filtered_status']=='complete','alternative gap')
                row.update(base=net,standard=ceiling(c,5),higher=ceiling(c,6))
                row['week']=dict(n=int(a['funded_sales']),net=units(a['filtered_net_usd']),
                    random=float(Decimal(a['matched_expected_usd'])*1_000_000),
                    less=units(a['without_best_sale_usd']),high=units(a['stress_net_usd']))
                row['five']=dict(n=int(b['filtered_closes']),net=int(b['filtered_prefix_net']),
                    random=float(b['equal_count_net_expectation']),less=int(b['filtered_minus_best_positive']),
                    high=int(b['stress_filtered_prefix_net']))
                for kind in ('week','five'):
                    t=row[kind]
                    require(0<=t['n']<=row['n'] and t['less']<=t['net'] and abs(t['random'])<100_000_000,'filter values')
                if i==1:
                    ordinary=turnover[f'{basket}/{period}/standard']
                    high=turnover[f'{basket}/{period}/higher']
                    x,y=ordinary['challenge'],high['challenge']
                    d=ordinary['closed_comparison']
                    require(ordinary['base']['net']==net and x['n']==y['n'] and x['hold_sol']==sol,'momentum base')
                    require(x['gross']-x['fees']==x['net']==d['price_change']+d['cost_saved']+net,'momentum difference')
                    row['turn']=dict(n=x['n'],net=x['net'],less=x['without_best'],high=y['net'],
                        saved=d['cost_saved'],price=d['price_change'])
    require(sum('base' in r for r in out.values())==41 and sum('turn' in r for r in out.values())==3,'comparison count')
    require(sum(r['gap'] for r in out.values())==5 and sum(r['canceled'] for r in out.values())==2,'gaps')
    return dict(names=names,rows=out)
