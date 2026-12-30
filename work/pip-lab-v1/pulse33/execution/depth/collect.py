"""Manually initiated, bounded public Bitstamp observations for two fixed UTC slots."""
from hashlib import sha256
from pathlib import Path
import runpy
import sys
import time

P=Path(__file__).resolve().parent
B=runpy.run_path(str(P/'basis.py'))
require=B['require']
SLOTS=B['SLOTS']


def sealed():
    freeze=B['read']('Freeze.json')
    require(freeze['frozen_ns']<SLOTS['First'][0],'late_freeze')
    require(all(sha256((P/name).read_bytes()).hexdigest()==digest
                for name,digest in freeze['files'].items()),'source_changed')
    return freeze


def prior():
    stamp=B['read']('EntryFreeze.json')
    require(stamp['trial_sha256']==sha256((P/'Freeze.json').read_bytes()).hexdigest(),'trial_changed')
    original=B['read']('FirstBook.json',stamp['first_sha256'])
    entries=B['read']('Entries.json',stamp['entries_sha256'])
    require(original['status']=='complete' and entries==B['entries'](original),'entry_changed')
    require(set(entries['targets'])==set(B['MARKETS']),'not_all_markets')
    require(original['finished_ns']<stamp['frozen_ns']<SLOTS['Second'][0],'missing_checkpoint')
    require(time.time_ns()-original['finished_ns']>=900*B['N'],'too_early')
    return entries['targets']


def take(visit,*,now,get,pick,parse,targets):
    """Capture first failure without attempting any other URL after it."""
    low,high=SLOTS[visit]
    start=now()
    require(low<=start<high,'outside_window')
    report=dict(research_only=True,orders=0,visit=visit,venue='Bitstamp',started_ns=start,
                status='pending',rules_receipt={},books=[])
    try:
        require((visit=='First')==(targets is None),'visit')
        rules=pick(get('/api/v2/markets/',report['rules_receipt']))
        report['rules']=rules
        last=B['V']['receipt'](report['rules_receipt'],'/api/v2/markets/',start,now())
        for m in B['MARKETS']:
            B['V']['market_rule'](rules[m],m)
        for market in B['MARKETS']:
            require(last<=now()<high,'deadline')
            row={'market':market,'receipt':{}}
            report['books'].append(row)
            path='/api/v2/order_book/'+market.lower().replace('-','')+'/'
            body=get(path,row['receipt'])
            last=B['V']['receipt'](row['receipt'],path,last,now())
            row.update(parse(body,market,last))
            term=targets[market] if targets is not None else None
            if term is not None:
                row.update(B['clip'](body['bids'],**term))
            B['inspect_book'](row,market,rules[market],term)
        report['finished_ns']=now()
        require(start<report['finished_ns']<high,'late')
        report['status']='complete'
    except Exception as exc:
        report['finished_ns']=now()
        report['status']='stopped'
        report['error_type']=type(exc).__name__
        if type(exc) is ValueError and str(exc).isascii() and str(exc).replace('_','').isalpha() and len(str(exc))<=36:
            report['issue']=str(exc)
    return report


def collect(visit):
    require(visit in SLOTS,'unknown_visit')
    low,high=SLOTS[visit]
    require(low<=time.time_ns()<high,'outside_window')
    sealed()
    targets=None if visit=='First' else prior()
    # Existing public GET uses direct TLS, no keys, redirects or retries.
    interface=B['pinned'](P.parent/'collect.py','0a8c5dbd5b3deccfa8bbbce7af81543f5743d16bc78cd2789e2ff8070df9279a')
    with (P/(visit+'Book.json')).open('xb') as out:
        report=take(visit,now=time.time_ns,get=interface['get'],pick=interface['pick'],
                    parse=interface['parse_book'],targets=targets)
        out.write(B['encode'](report))
    return {'visit':visit,'status':report['status'],'books':len(report['books']),
            'issue':report.get('issue'),'failure':report.get('error_type'),'orders':0}


if __name__=='__main__':
    if sys.argv[1:] not in (['First'],['Second']):
        raise SystemExit('Specify the approved UTC slot')
    print(B['encode'](collect(sys.argv[1])).decode().strip())
