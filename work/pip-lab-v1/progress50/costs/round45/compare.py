"""PIP-382. Apply fixed-ledger accounting only. No selection or repricing."""
from collections import Counter, defaultdict
import csv
from datetime import datetime,timedelta
from decimal import Decimal as D, localcontext
from io import StringIO
from itertools import product
import json


RULES = ('daily','25','27','29','31','35','37','41','43')
FEEDS = ('kucoin','binance')
WINDOWS = ('full','restart')
KEYS = tuple(product(WINDOWS,FEEDS,(0,200)))
BASE = D(8)
ZERO = D(0)


def dimensions(row):
    return row['window'], row['feed'], int(row['micro'])


def winner(rows, field):
    earned = defaultdict(D)
    for r in rows:
        earned[r['symbol']] += r[field]
    peak = max([ZERO,*earned.values()])
    names = sorted(s for s,x in earned.items() if x==peak and x>0)
    return (names[0] if names else ''), peak, len(names)


def lot(row, marks, m):
    c=m['efficiency']['split'](row)
    entry,exit_=m['churn']['sides'](row,marks)
    gross, net = D(row['gross']),D(row['net'])
    assert gross-net==c['total']
    if entry is not None and exit_ is not None:
        assert entry+exit_==c['price_drag']
    return dict(symbol=row['symbol'],gross=gross,net=net,buy_drag=entry,sell_drag=exit_,
                stops=int(row['reason']=='stop'), **c)


def amounts(rows, m):
    def total(k):
        return sum((r[k] for r in rows),ZERO)

    values={k:total(k) for k in ('gross','net','buy_commission','sell_commission',
                                  'buy_fixed','sell_fixed')}
    values['sales']=len(rows)
    values['stops']=sum(r['stops'] for r in rows)
    for side in ('buy','sell'):
        col=side+'_drag'
        missing=sum(r[col] is None for r in rows)
        values[col]=None if missing else total(col)
        values[side+'_marks_missing']=missing
    drag=values['drag']=total('price_drag')
    if values['buy_drag'] is not None and values['sell_drag'] is not None:
        assert drag == values['buy_drag'] + values['sell_drag']
    fees=values['fees']=sum(values[s+'_'+k] for s in ('buy','sell') for k in ('commission','fixed'))
    gross,net=values['gross'],values['net']
    assert gross-net==total('total')==fees+drag
    values.update(cash=BASE+net, no_fixed=BASE+net+values['buy_fixed']+values['sell_fixed'],
                  no_fees=BASE+net+fees, gross_cash=BASE+gross)
    assert values['cash'] <= values['no_fixed'] <= values['no_fees'] <= values['gross_cash']
    values.update(m['range_room']['classify'](gross,net,fees,drag))
    return values


def case(rule,title,a,trades,marks,m):
    n=m['separation']['check'](a,trades)
    assert n==len(trades)==int(a['sales']) and n>0
    for trade in trades:
        elapsed=datetime.fromisoformat(trade['exit'])-datetime.fromisoformat(trade['entry'])
        if trade['reason']=='early':
            assert rule=='35' and elapsed==timedelta(hours=7)
        if elapsed>timedelta(hours=24) or (elapsed==timedelta(hours=24) and trade['reason']=='stop'):
            assert rule=='43'
    records=[lot(s,marks,m) for s in trades]
    w,f,e=dimensions(a)
    result=dict(rule=rule,title=title,window=w,feed=f,micro=e,
        missing=int(a['missing']),unresolved=int(a['unresolved']),**amounts(records,m))
    assert result['cash']==D(a['cash']) and result['gross']==D(a['gross'])
    assert result['drag']+result['fees']==D(a['cost'])
    assert result['buy_fixed']==result['sell_fixed']==D(e)*n/1_000_000
    for metric in ('net','gross'):
        name,contribution,ties=winner(records,metric)
        result[metric+'_leader']=name
        result[metric+'_leader_gain']=contribution
        result[metric+'_leader_ties']=ties
        keep=[r for r in records if r['symbol']!=name]
        part=amounts(keep,m)
        assert part[metric]+contribution==result[metric]
        assert part['buy_fixed']==part['sell_fixed']==D(e)*len(keep)/1_000_000
        for k,v in part.items():
            result[metric+'_drop_'+k]=v
        removed=[r for r in records if r['symbol']==name]
        for k in ('net','gross'):
            assert part[k]+sum((r[k] for r in removed),ZERO)==result[k]
    assert result['net_leader']==a['top']
    assert result['net_drop_cash']==D(a['no_asset'])
    assert result['net_drop_cash']<=result['gross_drop_cash']
    assert result['gross_drop_gross_cash']<=result['net_drop_gross_cash']
    return result


def summary(rows):
    assert rows
    report=dict(cases=len(rows),sales=sum(r['sales'] for r in rows),stops=sum(r['stops'] for r in rows),
        unpriced=sum(r['missing'] for r in rows),unresolved=sum(r['unresolved'] for r in rows),
        unknown_buy_marks=sum(r['buy_marks_missing'] for r in rows),
        unknown_sell_marks=sum(r['sell_marks_missing'] for r in rows),
        leaders_changed=sum(r['gross_leader']!=r['net_leader'] for r in rows),
        two_different_positive_leaders=sum(bool(r['gross_leader'] and r['net_leader'])
            and r['gross_leader']!=r['net_leader'] for r in rows),
        gross_drop_loses_rescue=sum(r['net_drop_gross_cash']>BASE>=r['gross_drop_gross_cash'] for r in rows))
    def amounts_for(prefix):
        section={}
        for col in ('cash','no_fixed','no_fees','gross_cash'):
            vals=[r[prefix+col] for r in rows]
            section[col]=dict(gains=sum(x>BASE for x in vals),flat=sum(x==BASE for x in vals),
                              minimum=min(vals),maximum=max(vals))
        section['rescue']=dict(Counter(r[prefix+'rescue'] for r in rows))
        return section
    report['whole']=amounts_for('')
    for k in ('net','gross'):
        s=amounts_for(k+'_drop_')
        s['positive_leaders']=dict(Counter(r[k+'_leader'] or '(none)' for r in rows))
        s['ties']=sum(r[k+'_leader_ties']>1 for r in rows)
        report[k+'_drop']=s
    return report


def render(rows):
    buf=StringIO(newline='')
    writer=csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator='\n')
    writer.writeheader()
    for r in rows:
        assert list(r)==list(rows[0])
        writer.writerow({k:format(x,'f') if type(x) is D else x for k,x in r.items()})
    return buf.getvalue().encode('utf-8')


def build(p,m):
    prior=json.loads((p/'ops/Ninth.json').read_bytes())['stats']
    assert set(prior)==set(RULES)|{'0'}
    marks=m['breadth']['load'](p)
    out=[]
    by_rule={}
    with localcontext(prec=96):
        for rule in RULES:
            a,s=m['impulse']['load'](p) if rule=='daily' else m['reversal']['load'](p,rule)
            title=prior[rule]['title']
            accounts={dimensions(x):x for x in a}
            sales=defaultdict(list)
            for x in s:
                sales[dimensions(x)].append(x)
            assert len(accounts)==len(a)==8 and set(accounts)==set(sales)==set(KEYS)
            records=[case(rule,title,accounts[k],sales[k],marks,m) for k in KEYS]
            by_rule[rule]={'title':title}
            for window in WINDOWS:
                t=summary([r for r in records if r['window']==window])
                old=prior[rule][window]
                assert old['cases']==t['cases']==4
                assert old['counts']['cash']==t['whole']['cash']['gains']
                assert old['counts']['no_asset']==t['net_drop']['cash']['gains']
                by_rule[rule][window]=t
            out.extend(records)
        assert len(out)==72
        independent=m['critic']['check'](p,out)
        assert independent==len(out)
        prior_check=m['distance']['check'](p,out)
        reports={window:summary([r for r in out if r['window']==window]) for window in WINDOWS}
        for window,report in reports.items():
            assert prior['0'][window]['cases']==report['cases']==36
            assert prior['0'][window]['counts']['cash']==report['whole']['cash']['gains']
            for basis in ('net','gross'):
                for field in ('cash','no_fees','gross_cash'):
                    name=basis+'_drop'
                    report[name][field]['all_four_rules']=[key for key in RULES if
                        by_rule[key][window][name][field]['gains']==4]
        mis=[{k:r[k] for k in ('rule','window','feed','micro','net_leader','gross_leader',
                              'net_drop_gross_cash','gross_drop_gross_cash')}
                 for r in out if r['net_leader']!=r['gross_leader']]
        return render(out),dict(overall=summary(out),by_rule=by_rule,windows=reports,
            by_fee_feed={f'{w}/{f}/{micro}':summary([r for r in out if dimensions(r)==(w,f,micro)])
                         for w,f,micro in KEYS},
            prior=prior_check,independent=independent,archived_marks=len(marks),leader_changes=mis,
            historical=True,live_authority=False,actual_fees_known=False,verified_trades=0)


def tests():
    def lot(name,gross,net):
        return dict(symbol=name,gross=D(gross),net=D(net))
    r=[lot('A',3,1),lot('B',4,0),lot('C',2,1),lot('B',-2,-3)]
    assert winner(r,'net')==('A',1,2)
    assert winner(r,'gross')==('A',3,1)
    assert winner(r[1:2],'net')==('',0,0)
    assert winner(r[3:],'gross')==('',0,0)
    assert winner([],'gross')==('',0,0)
    assert winner(r[:3],'gross')==('B',4,1)
    assert winner(r[:3],'net')==('A',1,2)
    assert winner(r[1:3],'net')==('C',1,1)
    return 8
