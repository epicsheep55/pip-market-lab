"""Fixed account attribution by complete UTC sale month. No pricing or simulation."""
from calendar import monthrange
from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta, UTC
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATES = {'full':'2025-08-01T00:00Z','restart':'2026-08-01T00:00Z'}
END = '2026-12-01T00:00Z'
FEEDS = ('kucoin','binance')
FEES = ('0','200')
RULES = ('daily','r25','r27','r29','r31','r35','r37','r41')
CASES = tuple(product(RULES,DATES,FEEDS,FEES))
OWNERS = ('extension','median_day','critic','breadth','drawdown','horizons','peer_drop','concentration','omit_jump')
SCOPE = 'f3af4c7fd55ad85adbec887a59fd133ab622718eab1c846260feecfef7a79d68'
CONTROL = '5860dbc99db777c71d673382b16b309d74e8b8fe5455faa828e8ebd77f11a49d'
PINS = dict(zip(RULES,(
    'a1f2e7d20fa3356943ccc740ae271965bf89cef88d4ef2cae295a238c163bec3',
    '06ca4157ecc44a62128aa8cf62d98a08e1d184b574912ffc4508d822916261f9',
    'c8e21b3714da34eccfcc7e5788d2e81622e9d60bfa4c807c17596834bdff6dba',
    '705053a7a98842c46a4532e211da7062e65015ad9686dd2d83cb8294236ebb59',
    'e63a4682ce34b9d833bced1189816d45ab240040754350e3887d680069588a0b',
    'e5577d6b2cec657d6e68a120893e173d52da9f8692044e4a18317848bef96b4e',
    'f9728dae50503932f71c8ac3534af270e93c66e10ea161ebbbdfe207fef9543c',
    'f565d9c2234225dfd3540a27a8df23d6a22676b796b4ae880ee8342d6f70e11c'),strict=True))
PRIOR = {
    'ideas/round27/expansion/Monthly.csv':'7a8ac27d86e5cdd6a0ba91901080239e795dc56ae5524ed492cf388eb85025b7',
    'ideas/round29/expansion/Monthly.csv':'45e9efcb0ffff4ee1d28fc53f3e0fa839c378d7df76e57e3e283445b024b4961',
    'ideas/round31/expansion/Monthly.csv':'df1ce2bf2a5b95737c3a0df79fa5e4f17617a9c1dd45d5e4d9124dedb993366f',
    'ideas/round35/expansion/Monthly.csv':'ddd4745566e4e0c1d0ae266af9ebf0af48eed5259c3692bff5819bb87981bffc',
    'ideas/round37/Monthly.csv':'89521f6067790a4f5367f3897e9b9b7fbb292e286fa7409b79b9acb587ed1c9d',
    'ideas/round41/Monthly.csv':'879550798d71dac980d549a97403f06bb0722facc7233e2e7ffa834951b793b2',
}


def need(condition,detail):
    if not condition:
        raise ValueError(detail)


def guard():
    need(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.dont_write_bytecode and
         sys.flags.no_site and __debug__, 'use Python 3.12 -B -I -S')


def digest(raw):
    return sha256(raw).hexdigest()


def pinned(path,expected):
    need(path.resolve()==path and path.is_relative_to(ROOT),'unexpected path')
    raw = path.read_bytes()
    need(digest(raw)==expected,'changed input '+path.name)
    return raw


def packed(obj):
    return (json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')


def read(raw):
    source = csv.DictReader(StringIO(raw.decode('utf-8-sig'),newline=''),strict=True)
    need(source.fieldnames and len(set(source.fieldnames))==len(source.fieldnames),'invalid header')
    for r in source:
        need(None not in r and None not in r.values(),'invalid record')
        yield r


def table(rows):
    stream = StringIO(newline='')
    writer = csv.DictWriter(stream,tuple(rows[0]),lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode('ascii')


def month_set(window):
    first = datetime.fromisoformat(DATES[window])
    last = datetime.fromisoformat(END)
    need(first.day==1 and last.day==1 and not first.hour and not last.hour,'partial month')
    out = {}
    while first<last:
        days = monthrange(first.year,first.month)[1]
        out[first.strftime('%Y-%m')]=days
        first += timedelta(days=days)
    need(first==last and sum(out.values())=={'full':487,'restart':122}[window],'study calendar')
    return out


def stamp(label):
    value = datetime.fromisoformat(label)
    need(value.tzinfo==UTC and value.strftime('%Y-%m-%dT%H:00Z')==label, 'unaligned timestamp')
    return value


def reconcile(key,rows,account):
    rule,w,f,m = key
    last = ''
    cash,gross = D(8),D(0)
    need(account['missing']==account['unresolved']=='0' and int(account['sales'])==len(rows),'coverage')
    if rule!='daily':
        need(D(account['outstanding_debit'])==0 and not account['problem'] and
             D(account['remaining_cash'])==D(account['cash']),'unresolved account')
    for sale in rows:
        d,e,t = (stamp(sale[k]) for k in ('decision','entry','exit'))
        need(d.hour%6==0 and int((e-d).total_seconds())==3600 and
             last<sale['decision'] and DATES[w]<=sale['decision'] and e<=t and sale['exit']<END,
             'sale clock or occupied position')
        last = sale['exit']
        debit,credit = D(sale['debit']),D(sale['credit'])
        need(0<debit<=D(sale['cap'])<=min(D('.62'),cash/10) and credit>0 and
             D(sale['units'])>0 and credit-debit==D(sale['net']), 'settlement')
        gross += D(sale['gross'])
        cash += credit-debit
        need(cash==D(sale['settled']), 'chronological balance')
    need(cash==D(account['cash']) and gross==D(account['gross']) and
         cash==D(8)+gross-D(account['cost']),'closing mismatch')


def inputs():
    guard()
    pinned(HERE/'Scope.md',SCOPE)
    controls = json.loads(pinned(ROOT/'evidence/round41/Cases.json',CONTROL))
    for name,pin in PRIOR.items():
        pinned(ROOT/name,pin)
    accounts,cases = {},{k:[] for k in CASES}
    for rule in RULES:
        path = ROOT/'source' if rule=='daily' else ROOT/'ideas'/('round'+rule[1:])
        agreement = json.loads(pinned(path/'Agreement.json',PINS[rule]))
        ledger = (json.loads(pinned(path/'Receipt.json',agreement['primary']))
                  if rule=='daily' else agreement)
        pinned(path/'Reviews.csv',ledger['files']['Reviews.csv'])
        for name in ('Accounts.csv','Sales.csv'):
            for row in read(pinned(path/name,ledger['files'][name])):
                if rule=='daily':
                    if row['mode']!='daily' or row['signal']!=row['execution']:
                        continue
                    feed = row['signal']
                else:
                    feed = row['feed']
                key = rule,row['window'],feed,row['micro']
                need(key in cases,'unexpected case')
                if name=='Accounts.csv':
                    need(key not in accounts,'duplicate account')
                    accounts[key]=row
                else:
                    cases[key].append(row)
    need(set(accounts)==set(cases) and len(controls)==8 and len(cases)==64,'missing accounts')
    for key,rows in cases.items():
        account = accounts[key]
        ref = controls['|'.join(key[1:])]
        if key[0]=='daily':
            need(all(D(account[k])==D(ref[k]) for k in ('cash','gross','cost','sales','missing','unresolved')),
                 'wrong control')
        else:
            need(D(account['control'])==D(ref['cash']), 'changed baseline')
        reconcile(key,rows,account)
    return cases,accounts


def attribution(window,rows):
    amounts = {m:dict(n=0,gross=D(0),net=D(0),wins=0) for m in month_set(window)}
    previous = D(8)
    for row in rows:
        month = row['exit'][:7]
        part = amounts[month]
        current = D(row['settled'])
        part['n'] += 1
        part['wins'] += current>previous
        part['gross'] += D(row['gross'])
        part['net'] += current-previous
        previous = current
    return amounts


def strongest(values):
    best = max((v for v in values.values() if v>0),default=D(0))
    return (min(k for k,v in values.items() if v==best),best) if best else ('',best)

