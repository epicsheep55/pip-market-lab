"""Known-price regression checks, immutable prior evidence, and artificial fault tests."""
import csv
import io
import json
import zipfile
from pathlib import Path

from fixed import (BASE, HERE, LAB, LEFT, RIGHT, MONTHS, SYMBOLS, DAY, HOUR, HISTORICAL,
                   CALENDARS, PREVIOUS, orig, previous, read, require, dump, save, digest,
                   metadata, mood_data, old_market, parse_month, required_entries, validate_index)
from regenerate import old_signals,historical_archives,indicators,native
from simulate import history_cases,choices,replay
from compare import present,prior_files,match

EARLY_PLAN = '1cd800d6f04584b2c99c27a2f121f011abafae5c1f85b8a0c4b70a55f623fc3b'
OLD_RECEIPT = '4af28dae7e7ad6082e0b84c80b9c5eef2b299c1bd26289fb8c8e47e5f76a87e5'
OLD_TAPE = '761391255516741359daed3bdceb84a03d897089060fac157ae9127a4e9ec078'


def july(market):
    # Only exact historical names from the prior manifest, never an archive listing.
    root=LAB.parent/'pip-leap/architecture'
    records=json.loads(read(root/'manifest.json',OLD_TAPE))['sources']
    old={x['symbol']:x for x in records if x['month']=='2026-07'}
    require(set(old)==set(SYMBOLS),'July coverage')
    checks={}
    for ticker in SYMBOLS:
        name=ticker+'-1h-2026-07.zip'
        row=old[ticker]
        require(row['file']==name and row['bars']==row['hours']==744 and not row['inactive'],'July entry')
        folder=LAB.parent/'pip-eight-evidence/macro-archive' if ticker=='BTCUSDT' else root/'archive'
        blob=read(folder/name,row['sha256'])
        sidecar=folder/(name+'.CHECKSUM')
        require(sidecar.resolve()==sidecar,'unexpected historical checksum path')
        evidence=sidecar.read_bytes()
        item=dict(row,checksum_sha256=digest(evidence))
        reconstructed=parse_month(item,blob,evidence)
        require(reconstructed=={t:market[ticker][t] for t in range(orig.start('2026-07'),LEFT,HOUR)},
                'July disagreement '+ticker)
        checks[ticker]=dict(hours=len(reconstructed),zip_sha256=digest(blob),sidecar_sha256=digest(evidence))
    return checks


def synthetic():
    # The tiny artificial example uses an invented symbol and made-up prices.
    epoch=orig.start('2025-01')
    def monthly(bar,member='TEST-1h-2025-01.csv'):
        output=io.BytesIO()
        with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED) as writer:
            writer.writestr(member,(','.join(map(str,bar))+'\n').encode('ascii'))
        raw=output.getvalue()
        name='TEST-1h-2025-01.zip'
        side=(digest(raw)+'  '+name+'\n').encode()
        row=dict(file=name,month='2025-01',hours=1,sha256=digest(raw),checksum_sha256=digest(side))
        return row,raw,side
    bar=[epoch*1_000_000,2,3,1,2,500,(epoch+HOUR)*1_000_000-1,1000,5,250,500,0]
    valid=monthly(bar)
    require(parse_month(*valid)=={epoch:(2,3,1,2,1000,5,500)},'artificial valid example')
    failures=[]
    def reject(description,fn):
        try:
            fn()
        except (ValueError, KeyError, zipfile.BadZipFile):
            failures.append(description)
        else:
            raise ValueError('missed malformed '+description)
    for label,i,x in [('wrong period',0,epoch),('wrong end',6,epoch),('zero volume',5,0),
                      ('no prints',8,0),('nonfinite',3,'NaN'),('inconsistent low',3,3),
                      ('inconsistent high',2,1),('taker too high',10,1001),('bad quotes',7,8000)]:
        bad=list(bar)
        bad[i]=x
        reject(label,lambda:parse_month(*monthly(bad)))
    reject('wrong member',lambda:parse_month(*monthly(bar,'unrelated.csv')))
    reject('altered archive',lambda:parse_month(valid[0],valid[1]+b'1',valid[2]))
    reject('altered checksum',lambda:parse_month(valid[0],valid[1],valid[2]+b'1'))
    rows=[dict(symbol=s,month=m,file=name,hours=744 if m in ('2026-08','2026-10') else 720,
               bars=744 if m in ('2026-08','2026-10') else 720,inactive=0)
          for (s,m),name in required_entries().items()]
    require(len(validate_index(dict(complete=True,sources=rows)))==28,'synthetic calendar')
    reject('partial release',lambda:validate_index(dict(complete=False,sources=rows)))
    reject('missing symbol-month',lambda:validate_index(dict(complete=True,sources=rows[:-1])))
    reject('duplicate month',lambda:validate_index(dict(complete=True,sources=rows[:-1]+[rows[0]])))
    reject('inactive hour',lambda:validate_index(dict(complete=True,sources=[dict(rows[0],inactive=1)]+rows[1:])))
    checkday=orig.start('2025-08')
    synthetic_calendar={r:{} for r in orig.ROLES}
    for index,(role,closed,amount) in enumerate([(1,checkday-HOUR,200),(3,checkday-2*HOUR,10),
                                               (2,checkday-2*HOUR,10),(5,checkday+HOUR,900)]):
        when=checkday-(20+index)*HOUR
        synthetic_calendar[role][when]=dict(decision=when,final=closed,event='time',original_net=amount)
    score=choices('fixture','prior',synthetic_calendar,{},['2025-08'])['2025-08']
    require(score['monthly']==2 and len(score['scores'][1]['boundary'])==1 and
            score['scores'][5]['net']==0,'tie and chronology guards')
    return dict(rejected=len(failures),reasons=failures,strict_cutoff_and_tie=True)


def rehearsal(market,mood,protocol,full,stages,history):
    # Historical four-month cut. Its shorter terminal horizon can remove late entries.
    a,b=orig.start('2025-08'),orig.start('2025-12')
    local={s:{t:market[s][t] for t in range(a-168*HOUR,b,HOUR)} for s in SYMBOLS}
    calculated,proof=indicators(local,mood,a,b,a-168*HOUR)
    require(len(calculated)==488 and all(full[t]==v for t,v in calculated.items()),'rolling lookback')
    active,_=native(local,calculated,protocol,a,b)
    for role in orig.ROLES:
        filtered={t:r for t,r in stages['validation'][role].items() if t+(1+protocol['hours'][role-1])*HOUR<b}
        require(active[role]==filtered,'shorter terminal horizon')
    book=replay(protocol,local,stages['explore'],active,'extension','explore',a,b)
    require(all(choice==history['validation']['choices'][m]['monthly']
                for m,choice in ((m,row['monthly']) for m,row in book['choices'].items())),'monthly choice mismatch')
    fields=present(book,'extension',local['SOLUSDT'][a+HOUR][0],local['SOLUSDT'][b-HOUR][0])
    require(len(fields['Reviews'])==18*488 and len(fields['Accounts'])==18 and len(fields['Months'])==72,
            'four-month rehearsal')
    reread=present(json.loads(dump(book)),'extension',local['SOLUSDT'][a+HOUR][0],local['SOLUSDT'][b-HOUR][0])
    require(dump(fields)==dump(reread),'unstable presentation order')
    return dict(timestamps=len(calculated), indicator_digest=proof,
                counts={k:len(v) for k,v in fields.items()},digest=digest(dump(fields)))


def earlier():
    read(HERE.parent/'Plan.md',EARLY_PLAN)
    receipt=json.loads(read(BASE.parent/'Receipt.json',OLD_RECEIPT))
    require(receipt['files']['Calendars.json']==CALENDARS,'prior calendar digest')
    require(receipt['files']['second_reader/Reconstruction.json']==HISTORICAL,'prior result digest')
    calendar=json.loads(read(BASE.parent/'Calendars.json',CALENDARS))['calendars']
    protocol,desc=metadata()
    mood=mood_data(protocol)
    require(all(x in mood for x in range(LEFT-DAY,RIGHT-DAY,DAY)),'missing extension sentiment')
    prices=old_market(protocol,desc)
    original=july(prices)
    signals,feature_proof=old_signals(prices,mood,desc,protocol)
    stages,roles=historical_archives(prices,signals,protocol,calendar)
    books=history_cases(protocol,prices,stages)
    target=json.loads(read(BASE/'Reconstruction.json',HISTORICAL))['majors']
    require(json.loads(dump(books))==target,'PIP-195 funding or scores changed')
    files=prior_files(receipt)
    primary={}
    for phase,book in books.items():
        sol=prices['SOLUSDT']
        primary[phase]=match(files,present(book,phase,sol[book['first']+HOUR][0],
                                          sol[book['exclusive']-HOUR][0]),phase)
    initial=choices('extension','later',stages['later'],{},MONTHS[:1])
    info=dict(lead_plan=EARLY_PLAN,prior_plan=receipt['files']['Plan.md'],reader=PREVIOUS,
              original=HISTORICAL,previous_receipt=OLD_RECEIPT,original_manifest=OLD_TAPE,
              protocol=orig.PROTOCOL,protocol_sources=protocol['sources']['majors'],mood_digest=protocol['mood'],
              sentiment_context_days=len(range(LEFT-DAY,RIGHT-DAY,DAY)),july=original,
              feature_rows=len(signals),feature_sha256=feature_proof,calendars=roles,
              independent_prior_replay=digest(dump(books)),matched_prior=primary,initial_choice=initial,
              synthetic=synthetic(),old_four_month_clock=rehearsal(prices,mood,protocol,signals,stages,books))
    return info,protocol,stages['later'],prices,mood
