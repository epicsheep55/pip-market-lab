"""Supplemental accounting and chronology checks, separate from the independent review."""
from pathlib import Path
from math import prod, fsum
from statistics import median
from zipfile import ZipFile
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from model import COST, INIT, BILL, SCHEDULES, JAN, HERE, parse, read_archive, choices, dump, now, sha

def load(name):
    return json.loads((HERE/name).read_bytes())

def check_source(path):
    for name,digest in load('ChecksSeal.json')['files'].items():
        if sha(HERE/name)!=digest:
            raise ValueError(name)
    table,summary=read_archive(path)
    assert not summary['invalid_months']
    expected=load('Spending.json')
    breadth=load('breadth/Result.json')
    independent_counts=load('independent/Counts.json')
    n=0
    max_diff=0
    def check(x,y,exact=False):
        nonlocal n,max_diff
        n+=1
        if exact:
            assert x==y,(x,y)
        else:
            err=abs(x-y)
            max_diff=max(err,max_diff)
            assert err<=1e-5,(x,y)
    with ZipFile(path) as z:
        counts=parse(z.read(z.namelist()[0]).decode('latin1').splitlines(),'Number of Firms in Portfolios',True)
    for era,region in [('firms',counts),('firms_jan2016_june2026',counts[JAN[2016]:JAN[2016]+126])]:
        for label,index in [('big',31),('small',15)]:
            f=[row[index] for row in region]
            for measure,x in dict(minimum=min(f),median=median(f),maximum=max(f),n=len(f),one=f.count(1),below10=sum(i<10 for i in f)).items():
                check(independent_counts[f'{era}/{label}/value'][measure],x,True)
    for cost,(c,d) in COST.items():
        def drift(rows,wait):
            balances=[INIT/(1+c)/32]*32
            paid=0
            low=float('inf')
            getnet=lambda:fsum(balances)*(1-c)
            for t,row in enumerate(rows):
                if t==wait:
                    saved=getnet()
                    low=saved
                if t>=wait and getnet()>=INIT+BILL:
                    fraction=BILL/getnet()
                    balances=[bal-bal*fraction for bal in balances]
                    paid+=1
                balances=[bal*(1+r)*(1-d) for bal,r in zip(balances,row,strict=True)]
                if t>=wait:
                    low=min(low,getnet())
            full=paid==len(rows)-wait
            return dict(saved=saved, end=getnet(),paid=paid,below=getnet()<INIT,full=full,
                floor=full and low>=INIT,joint=full and low>=INIT and getnet()>=saved,
                unimpaired=full and low>=saved,retained=full and getnet()>=saved)
        for wait,h in SCHEDULES:
            for era in ['all','later']:
                years=choices(table,wait+h,era)[0]
                if not years:
                    continue
                rows=[drift(table[JAN[y]:JAN[y]+wait+h],wait) for y in years]
                ref=expected[f'{wait}/{h}/{era}/drift/{cost}']
                for k in ['full','joint','unimpaired','below','retained','floor']:
                    check(sum(r[k] for r in rows),ref[k],True)
                for k in ['saved','end','paid']:
                    check(median(r[k] for r in rows),ref['median_'+k],k=='paid')
        indexes={'narrow':(15,31),'broad':(10,11,14,15,26,27,30,31),'mix':tuple(range(32))}
        factor=lambda row,idx:1+fsum(row[i] for i in indexes[idx])/len(indexes[idx])
        def liquid(rows,name):
            return INIT*(1-c)/(1+c)*prod(factor(row,name) for row in rows)*(1-d)**len(rows)
        def units(rows,a,b,wait):
            saved=liquid(rows[:wait],a)
            qty=saved if a==b else saved*(1-c)/(1+c)
            price=1
            low=qty
            hits=0
            for row in rows[wait:]:
                if price*qty>=INIT+BILL:
                    qty-=BILL/price
                    hits+=1
                price*=factor(row,b)*(1-d)
                low=min(low,price*qty)
            end=price*qty
            full=hits==len(rows)-wait
            return dict(full=full,joint=full and low>=INIT and end>=saved,below=end<INIT,
                 paid=hits,end=end,profit=end+hits*BILL-saved,low=low,saved=saved)
        for era in ['all','later']:
            years=choices(table,180,era)[0]
            for a in indexes:
                for b in indexes:
                    rows=[units(table[JAN[y]:JAN[y]+180],a,b,120) for y in years]
                    cmp=breadth[f'{era}/{cost}']['crossover'][f'{a}/{b}']
                    for key in ['full','joint','below']:
                        check(sum(t[key] for t in rows),cmp[key],True)
                    for key in ['paid','end','profit']:
                        check(median(t[key] for t in rows),cmp['median_'+key],key=='paid')
        for year,wait,h in [(1964,180,120),(1989,180,120),(2009,120,60)]:
            sample=units(table[JAN[year]:JAN[year]+wait+h],'narrow','narrow',wait)
            recorded=load('Disjoint.json')[f'{wait}/{h}/all/value/{cost}/{year}']
            for key in ['saved','paid','end','profit','low','joint']:
                check(sample[key],recorded[key], key in ['paid','joint'])
    # Direct check of the two adjacent launches under base charges.
    c,d=COST['base']
    calendar={}
    for horizon in [12,16]:
        ref=load('Holding.json')[f'{horizon}/all/value/base']
        prev=load('Holding.json')['12/all/value/base']
        check(ref['first_max_launch'],2009,True)
        check(prev['first_min_launch'],2008,True)
        earlier=liquid(table[JAN[2008]:JAN[2009]],'narrow')
        fresh=liquid(table[JAN[2009]:JAN[2009]+horizon],'narrow')
        continued=liquid(table[JAN[2008]:JAN[2009]+horizon],'narrow')
        check(prev['minimum'],earlier)
        check(ref['maximum'],fresh)
        check(continued,earlier*fresh/(INIT*(1-c)/(1+c)))
        calendar[str(horizon)]=dict(early_end_2008=earlier,early_continued=continued,fresh_2009=fresh)
    return dict(n=n,max_difference=max_diff,adjacent_launches=calendar)

if __name__=='__main__':
    assert __debug__
    obj=check_source(sys.argv[1])
    if sys.argv[2:]==['--write']:
        dump('Checks.json',dict(verified=now(),result=obj))
    else:
        assert obj==load('Checks.json')['result']
    print(obj)
