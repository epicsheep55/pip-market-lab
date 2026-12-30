"""Exercise the frozen PIP-182 implementation with invented price histories."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from panel import D,HERE,LEAD,SOURCE,MANIFEST,DESIGN,CRITIC,SYMBOLS,Bar,days,h,need,read,save
from capacity import MODES,signal
from datetime import date
from fractions import Fraction
from collections import Counter
import json
sys.path.insert(0,str(LEAD))
import replay as lead

SEAL='ea7e7dc869f3cc1d7d852cf6c985ac242240f4a4938c216560b19fa56758fafb'
MON=date(2026,3,2)
DEFAULT={'ADA':30,'ATOM':25,'BNB':20,'ETC':15,'ETH':8,'BTC':2}
passed=Counter()

def test(name,ok):
    need(ok,name)
    passed[name]+=1

def fixture(first=DEFAULT,second=DEFAULT):
    px={s:{d:Bar(100,100,100,100) for d in days(MON-30*D,MON+15*D)} for s in SYMBOLS}
    for t,rets in ((MON,first),(MON+7*D,second)):
        for s in SYMBOLS:
            end=100+rets.get(s,-1)
            px[s][t-2*D]=Bar(100,max(end,100),min(end,100),end)
    return px

def replay(px,mode,count=14,cost='standard'):
    old=lead.WINDOWS
    try:
        lead.WINDOWS={'trial':(MON,MON+(count-1)*D)}
        return lead.simulate(px,'trial',cost,mode)
    finally:
        lead.WINDOWS=old

def challenges():
    test('seven_bars_required',lead.eligible(MON,MON+6*D) and not lead.eligible(MON,MON+5*D)
         and not lead.eligible(MON+D,MON+7*D))
    for mode in MODES:
        px=fixture({s:10 for s in SYMBOLS})
        cmp=lead.plan_decision(px,MON,mode)
        test('tie',cmp['order']==list(SYMBOLS) and cmp['entrants']==([] if mode=='Relative' else list(SYMBOLS[:3])))
        sample=fixture()
        baseline=lead.plan_decision(sample,MON,mode)
        for k in (-31,-29,-3,-1,0,1,6):
            sample['ADA'][MON+k*D]=Bar(1,1,1,1)
            test('clock_exclusion',lead.plan_decision(sample,MON,mode)==baseline)
        bare={s:{k:v for k,v in bars.items() if k in (MON-30*D,MON-2*D)} for s,bars in sample.items()}
        test('only_two_saturdays',lead.plan_decision(bare,MON,mode)==baseline)
        for k in (-30,-2):
            bars=fixture()
            bars['ADA'][MON+k*D]=Bar(200,200,200,200) if k==-30 else Bar(60,60,60,60)
            test('both_inputs_matter','ADA' not in lead.plan_decision(bars,MON,mode)['entrants'])
        for n in range(13):
            table=fixture({s:20-i for i,s in enumerate(SYMBOLS[:n])})
            compare=lead.plan_decision(table,MON,mode)
            pred=signal(table,MON,mode)
            test('breadth_and_ranks',compare['entrants']==pred['entry'] and set(compare['keep'])==pred['stay']
                 and all(compare['ranks'][k]<=3 for k in compare['entrants']))
        # A name never bought before cannot enter directly from rank four.
        _,_,_,_,rev=replay(fixture(),mode)
        test('rank_four_excluded',rev[0]['bought']=='ADA ATOM BNB' and 'ETC' not in rev[0]['requests'])
        # Opening stop at and beyond the barrier. A fourth-ranked name cannot fill the slot.
        for price in (85,84):
            table=fixture()
            table['ADA'][MON+7*D]=Bar(price,100,79,100)
            _,sales,_,_,reviews=replay(table,mode)
            lot=next(o for o in sales if o['ticker']=='ADA')
            test('opening_stop_precedes_rebuy',lot['reason']=='gap' and lot['exit_ticks_num']==price
                 and lot['exit_ticks_den']==1 and reviews[1]['sold_today']=='ADA' and not reviews[1]['bought']
                 and reviews[1]['open_after']=='ATOM BNB' and len(sales)==3)
        # A failed breadth test blocks a fill, including after a stop, but cannot force an exit alone.
        table=fixture(second={'ADA':30,'ATOM':25,'BNB':20,'ETC':15,'ETH':8})
        table['BNB'][MON+6*D]=Bar(100,100,85,100)
        _,_,_,_,reviews=replay(table,mode)
        test('retain_despite_breadth',reviews[1]['positive']==5 and reviews[1]['retained']=='ADA ATOM'
             and not reviews[1]['eligible'] and not reviews[1]['bought'])
        # One future low cannot affect admission or cause an intraday replacement.
        table=fixture()
        before=replay(table,mode)[4][0]
        table['ADA'][MON]=Bar(100,100,85,100)
        _,sales,_,_,after=replay(table,mode)
        test('new_low_stop_no_lookahead',before==after[0] and sales[0]['reason']=='stop'
             and sales[0]['elapsed']==0 and sales[0]['exit_ticks_num']==85 and 'ETC' not in before['bought'])
        # Three different final-day phases. The ticker sold at the open sorts last alphabetically.
        table=fixture()
        table['BNB'][MON+6*D]=Bar(75,100,72,98)
        table['ATOM'][MON+6*D]=Bar(86,100,85,99)
        table['ADA'][MON+6*D]=Bar(100,111,96,111)
        _,sales,_,_,_=replay(table,mode,count=7)
        test('last_day_stop_order',[(r['ticker'],r['reason'],r['exit_ticks_num']) for r in sales]==
             [('BNB','gap',75),('ATOM','stop',85),('ADA','end',111)])
        for kind in ('opening','intraday','terminal'):
            table=fixture()
            for s in ('BNB','ATOM','ADA'):
                table[s][MON+6*D]={'opening':Bar(85,100,84,98),'intraday':Bar(100,100,85,100),
                                   'terminal':Bar(100,100,86,99)}[kind]
            _,sales,_,_,_=replay(table,mode,count=7)
            test('alphabetical_phase_order',[r['ticker'] for r in sales]==['ADA','ATOM','BNB'])
        table=fixture(second={'DOGE':60,'XRP':50,'ETC':40,'LINK':30,'TRX':20,'ADA':10,'BTC':1,'ETH':2})
        _,_,_,_,reviews=replay(table,mode)
        test('below_fifth_retained',('ADA' in reviews[1]['retained'].split())==(mode!='Keep'))
        # A weekly disposal at the open must preempt a lower print later that day.
        table=fixture(second={})
        table['ADA'][MON+7*D]=Bar(90,100,10,95)
        _,sales,_,_,_=replay(table,mode)
        test('weekly_precedes_low',sales[0]['ticker']=='ADA' and sales[0]['exit_ticks_num']==90
             and sales[0]['reason'] in ('rank','nonpositive'))
    # Unequal BTC, ETH, BNB initial prices ensure a price-weighted comparison fails.
    table=fixture({'ADA':10,'ETH':15,'BTC':10,'BNB':5,'ATOM':20,'XLM':4,'XRP':2})
    table['ETH'][MON-30*D]=Bar(500,500,500,500)
    table['ETH'][MON-2*D]=Bar(575,575,575,575)
    p=lead.plan_decision(table,MON,'Relative')
    test('exact_reference_mean',p['mean']==Fraction(1,10) and p['entrants']==['ATOM','ETH']
         and 'ADA' not in p['keep'] and 'BTC' not in p['keep'])
    p=lead.plan_decision(fixture({'ADA':-1,'ATOM':0,'BTC':-10,'ETH':-8,'BNB':-6}),MON,'Relative')
    test('own_return_must_be_positive',p['mean']==Fraction(-2,25) and not p['keep'])
    table=fixture(second={'ADA':10,'ETH':15,'BTC':10,'BNB':5,'ATOM':20,'XLM':4,'XRP':2})
    _,sales,_,_,_=replay(table,'Relative')
    test('retention_equality_fails',next(o['reason'] for o in sales if o['ticker']=='ADA')=='benchmark')
    for fee in (3100,6200):
        required=620_000+2*fee
        for equity_step in (-1,0,1):
            for free_step in (-1,0,1):
                test('funding_threshold',lead.can_buy(required*10+equity_step,required+free_step,fee)==
                     (equity_step>=0 and free_step>=0))

def bad_sources():
    # Bypass only the digest layer in this process to test the parser beneath it.
    # The unmodified lead function verifies every other input, and no file is changed.
    original=lead.checked_file
    for file,kind in (('prices','missing'),('prices','duplicate'),('prices','bad_bar'),
                      ('prices','extra_precision'),('support','repeated'),('support','late'),
                      ('support','zero_volume'),('support','no_trades')):
        path=SOURCE/file/'ADA.csv'
        payload=read(path).decode('ascii').splitlines()
        info=payload[1].split(',')
        if kind=='missing':
            del payload[1]
        elif kind in ('duplicate','repeated'):
            payload[2]=payload[1]
        else:
            column,value={'bad_bar':(2,'0.001'),'extra_precision':(1,'0.041250001'),'late':(2,str(1+int(info[2])) if kind=='late' else ''),
                          'zero_volume':(1,'0'),'no_trades':(3,'0')}[kind]
            info[column]=value
            payload[1]=','.join(info)
        edited=('\n'.join(payload)+'\n').encode('ascii')
        def fake(p,d):
            return edited if p==path else original(p,d)
        try:
            lead.checked_file=fake
            try:
                lead.load_prices()
            except ValueError:
                test('invalid_panel',True)
            else:
                test('invalid_panel',False)
        finally:
            lead.checked_file=original

if __name__=='__main__':
    proof=json.loads(read(LEAD/'Computed.json',SEAL))
    frozen=json.loads(read(LEAD/'Freeze.json',proof['freeze']))
    need(frozen['plan']==DESIGN and frozen['source']==MANIFEST and h(LEAD/'replay.py')==frozen['method'])
    read(HERE/'Plan.md',CRITIC)
    challenges()
    bad_sources()
    result=dict(lead=frozen['method'],seal=SEAL,method=h(HERE/'challenge.py'),checks=dict(passed),total=sum(passed.values()))
    print(save('Challenge.json',result),result)
