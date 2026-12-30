"""PIP-464. Check the public shape and chronology of crossed exports without prices.
Use 'labels.py' for synthetic mutations, or 'labels.py check' after the lead publishes.
"""
import csv
from datetime import datetime, timedelta, UTC
from hashlib import sha256
from io import StringIO
from itertools import product
from pathlib import Path
import json
import sys

HERE=Path(__file__).resolve().parent
TEAM=HERE.parent
SCHEDULE=HERE.parents[2]/'relay128/ideas/breadth/Schedule.csv'
PIN='f194086a83480e943a079bb411b6e233962528cc6c8618a206c40de0d74fa53c'
CAL='feed decision symbol rising hours'.split()
BASE='window signal execution micro decision symbol'.split()
REV=BASE+'status hours'.split()
SALE=BASE+'entry exit reason units buy sell debit credit net gross settled cap hours'.split()
FEEDS=('kucoin','binance')
PATHS={(w,s,e,m) for w,s,e,m in product(('full','restart'),FEEDS,FEEDS,('0','200')) if e!=s}
H=timedelta(hours=1)
STEP=6*H
NAMES=set('BNB BTC ETH SOL TAO XRP ZEC'.split())


class Invalid(ValueError):
    pass


def demand(ok, message):
    if not ok:
        raise Invalid(message)


def stamp(t):
    return t.strftime('%Y-%m-%dT%H:00Z')


def labels(start,end):
    while start<end:
        yield start
        start+=STEP


def parse(raw,fields,limit):
    demand(len(raw)<=8*1024*1024,'file size')
    reader=csv.reader(StringIO(raw.decode('ascii'),newline=''),strict=True)
    demand(next(reader,None)==fields,'header')
    for num,fields_in in enumerate(reader,1):
        demand(num<=limit,'row bound')
        demand(len(fields_in)==len(fields),'row width')
        yield dict(zip(fields,fields_in,strict=True))


def read(path):
    with Path(path).open('rb') as stream:
        raw=stream.read(8*1024*1024+1)
    demand(len(raw)<=8*1024*1024,'file size')
    return raw


def check(raw_schedule,raw_reviews,raw_sales,starts,end,universe):
    expected={w:[stamp(t) for t in labels(start,end)] for w,start in starts.items()}
    dates={stamp(t):t for t in labels(starts['full'],end)}
    n_reviews=4*sum(map(len,expected.values()))
    calendar={}
    for row in parse(raw_schedule,CAL,2*len(dates)):
        f,d,s,r,h=[row[key] for key in CAL]
        demand(f in FEEDS and d in dates and (f,d) not in calendar,'schedule key')
        demand(r in tuple('01234567'),'breadth')
        demand(not s or (s in universe and int(r)>=4),'schedule symbol')
        demand(h==(('72' if r=='7' else '24') if s else ''),'scheduled duration')
        calendar[f,d]=(s,h)
    demand(len(calendar)==2*len(dates),'schedule coverage')

    def identify(r):
        key=tuple(r[k] for k in BASE[:4])
        demand(key in PATHS,'crossed path')
        window,signal,_,_=key
        d=r['decision']
        demand(d in dates and dates[d]>=starts[window],'decision clock')
        demand((r['symbol'],r['hours'])==calendar[signal,d],'signal appointment')
        return key,d

    sales={}
    previous={}
    for row in parse(raw_sales,SALE,n_reviews):
        key,d=identify(row)
        demand((key,d) not in sales,'duplicate sale')
        demand(previous.get(key,'')<d,'sale order')
        previous[key]=d
        demand(all(row.values()),'incomplete sale')
        start=dates[d]+H
        expiry=start+int(row['hours'])*H
        demand(expiry<end and row['entry']==stamp(start),'entry or expiry')
        if row['reason']=='time':
            demand(row['exit']==stamp(expiry),'time exit')
            exit_at=expiry
        else:
            demand(row['reason']=='stop','exit reason')
            try:
                exit_at=datetime.fromisoformat(row['exit'])
            except ValueError as exc:
                raise Invalid('exit format') from exc
            demand(exit_at.tzinfo==UTC and stamp(exit_at)==row['exit'] and
                   exit_at.minute==exit_at.second==exit_at.microsecond==0 and
                   start<=exit_at<expiry,'stop exit')
        sales[key,d]=exit_at

    seen=set()
    occupied={}
    counts={path:0 for path in PATHS}
    joined=set()
    for row in parse(raw_reviews,REV,n_reviews):
        key,d=identify(row)
        demand((key,d) not in seen,'duplicate review')
        seen.add((key,d))
        ticks=expected[key[0]]
        demand(counts[key]<len(ticks) and ticks[counts[key]]==d,'review order')
        counts[key]+=1
        t=dates[d]
        status=row['status']
        if not row['symbol']:
            correctly='blank'
        elif key in occupied and t<=occupied[key]:
            correctly='busy'
        elif t+(int(row['hours'])+1)*H>=end:
            correctly='late'
        elif (key,d) in sales:
            correctly='bought'
        else:
            # Eligibility refusal at one of two gates cannot be inferred from labels.
            demand(status in ('close','open'),'no eligible refusal or sale')
            correctly=status
        demand(status==correctly,'review priority')
        if correctly=='bought':
            occupied[key]=sales[key,d]
            joined.add((key,d))
    demand(len(seen)==n_reviews and all(counts[k]==len(expected[k[0]]) for k in PATHS),'review coverage')
    demand(joined==sales.keys(),'unmatched sale')
    return dict(paths=len(PATHS),reviews=len(seen),sales=len(sales),unmatched=0,
                schedule_sha256=sha256(raw_schedule).hexdigest(),
                reviews_sha256=sha256(raw_reviews).hexdigest(),sales_sha256=sha256(raw_sales).hexdigest())


def check_exports(reviews_path=TEAM/'Reviews.csv',sales_path=TEAM/'Sales.csv'):
    """Validate all 8 crossed PIP-464 histories. Raise on any discrepancy."""
    schedule=read(SCHEDULE)
    demand(sha256(schedule).hexdigest()==PIN,'frozen schedule hash')
    starts=dict(full=datetime(2025,8,1,tzinfo=UTC),restart=datetime(2026,8,1,tzinfo=UTC))
    return check(schedule,read(reviews_path),read(sales_path),starts,
                 datetime(2026,12,1,tzinfo=UTC),NAMES)


def pack(rows,fields):
    buf=StringIO(newline='')
    writer=csv.DictWriter(buf,fields,lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode('ascii')


def synthetic():
    start=datetime(2001,1,1,tzinfo=UTC)
    end=start+120*H
    starts=dict(full=start,restart=start+24*H)
    calendar=[]
    reviews=[]
    sales=[]
    def at(i):
        return stamp(start+i*H)
    for signal in FEEDS:
        for i in range(0,120,6):
            s='LAB_A' if signal=='kucoin' else 'LAB_B'
            if i in (6,60,102):
                s=''
            if i==36:
                s='LAB_C'
            h=('72' if i==48 or i==36 and signal=='kucoin' else '24') if s else ''
            calendar.append(dict(feed=signal,decision=at(i),symbol=s,rising='7' if h=='72' else '5',hours=h))
    for window,signal,execution,micro in sorted(PATHS):
        for r in calendar:
            if r['feed']!=signal or r['decision']<stamp(starts[window]):
                continue
            i=int((datetime.fromisoformat(r['decision'])-start)/H)
            common=dict(window=window,signal=signal,execution=execution,micro=micro,
                        decision=r['decision'],symbol=r['symbol'],hours=r['hours'])
            # Hand-coded expected states. A six-hour early exit still blocks its own review.
            state={0:'bought',6:'blank',12:'busy',18:'busy',24:'busy' if window=='full' else 'close',
                   30:'open',36:'bought',42:'busy',48:'late',54:'bought',60:'blank',66:'busy',
                   72:'busy',78:'busy',84:'close',90:'bought',96:'busy',
                   102:'blank',108:'busy',114:'busy'}[i]
            reviews.append(dict(**common,status=state))
            if state=='bought':
                sale=dict.fromkeys(SALE,'opaque')
                sale.update(common,entry=at(i+1),exit=at(42 if i==36 else i+25),
                            reason='stop' if i==36 else 'time')
                sales.append(sale)
    def validate(c=calendar,r=reviews,s=sales):
        return check(pack(c,CAL),pack(r,REV),pack(s,SALE),starts,end,{'LAB_A','LAB_B','LAB_C'})
    sample=validate()
    demand((sample['paths'],sample['reviews'],sample['sales'])==(8,144,28),'fixture total')
    errors={}
    def reject(name,expected,**data):
        try:
            validate(**data)
        except Invalid as exc:
            demand(str(exc)==expected,'unexpected rejection '+name+' '+str(exc))
            errors[name]=expected
        else:
            raise AssertionError('false acceptance '+name)
    def change(items,i,**updates):
        return [*items[:i],dict(items[i],**updates),*items[i+1:]]
    for field,items in [('r',reviews),('s',sales)]:
        for tag,patch in [('swapped',dict(signal='kucoin',execution='binance')),
                          ('same_feed',dict(execution='binance')),('unknown',dict(signal='other')),
                          ('ambiguous',dict(execution='kucoin|binance')),('empty',dict(execution='')),
                          ('hours',dict(hours='72')),('symbol',dict(symbol='LAB_C'))]:
            reject(field+'_'+tag,'signal appointment' if tag in ('swapped','symbol','hours') else
                   'crossed path',**{field:change(items,0,**patch)})
    reject('same_symbol_swapped_hold','signal appointment',
           s=change(sales,1,signal='kucoin',execution='binance'))
    reject('both_swapped','signal appointment',r=change(reviews,0,signal='kucoin',execution='binance'),
           s=change(sales,0,signal='kucoin',execution='binance'))
    reject('bad_fee','crossed path',r=change(reviews,0,micro='0.0'))
    reject('repeated_review','duplicate review',r=[reviews[0],*reviews[0:-1]])
    reject('repeated_sale','duplicate sale',s=[sales[0],*sales])
    reject('missing_clock','review coverage',r=reviews[:-1])
    reject('missing_purchase','no eligible refusal or sale',s=sales[1:])
    reject('late_refusal','review priority',r=change(reviews,8,status='open'))
    reject('sale_hour_free','review priority',r=change(reviews,7,status='close'))
    reject('blank_busy','review priority',r=change(reviews,1,status='busy'))
    reject('busy_late','review priority',r=change(reviews,16,status='late'))
    reject('sale_as_refusal','review priority',r=change(reviews,0,status='open'))
    reject('entry_clock','entry or expiry',s=change(sales,0,entry=at(2)))
    reject('elapsed_scheduled','time exit',s=change(sales,0,exit=at(24)))
    reject('stop_at_expiry','stop exit',s=change(sales,1,exit=at(61)))
    reject('stop_before_entry','stop exit',s=change(sales,1,exit=at(36)))
    reject('wrong_schedule','scheduled duration',c=change(calendar,0,hours='72'))
    return dict(scope='Synthetic labels and chronology. No monetary values or prices interpreted.',
                sample=sample,rejected=errors,
                limit='Consistent substitutions of price provenance cannot be identified from labels alone. Close versus open refusals also need separate execution evidence.')


if __name__=='__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode
            and sys.flags.isolated and sys.flags.no_site):
        raise SystemExit('Requires Python 3.12 -B -I -S')
    if sys.argv[1:]==['check']:
        print(json.dumps(check_exports(),sort_keys=True))
    elif not sys.argv[1:]:
        result=synthetic()
        demand(json.loads((HERE/'LabelTests.json').read_text('ascii'))==result,'synthetic receipt')
        print('Verified synthetic path labels',len(result['rejected']),'mutations rejected')
    else:
        raise SystemExit('Use no arguments for synthetic checks or check for the frozen paths')
