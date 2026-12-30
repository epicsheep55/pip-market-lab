"""Compile the final display only from the declared public, checksum-pinned receipts."""
from pathlib import Path
from collections import Counter
import json,runpy
HERE=Path(__file__).resolve().parent
load=lambda name:runpy.run_path(str(HERE/name))
w=load('window.py')
g=w['base']
op=g['OP']
fixed=g['fixed']
instant=g['instant']
RECEIPT='3c6a3510d3ab42cde4643d9d226ddd4965dc8eac1fee4377a2b398e6d7b4e55f'
MEMORY='95c4678fcb4af847b5260bc0bef75b761a8a0db51c3746fe9e2c7d45c58f1574'
PRE='43823076391cdcb40f97da601a71d77bac54703400852c75d3be89cc7cfed0b9'
approved_labels={'no_checks':'Skipped','no_pair':'No pair','partial_reports':'Partial'}


def totals():
    first=g['load_first']()
    receipt=json.loads(fixed(HERE.parent/'dataset/Receipt.json',RECEIPT))
    mem=json.loads(fixed(op/'Memory.json',MEMORY))
    baseline=json.loads(fixed(op/'BaselineScans.json',PRE))['before']
    assert [[r[k] for k in ('cycle','reports','candidates','requested','pairs')] for r in baseline]==[
        [17664,0,3,0,0],[17683,2,2,1,1]]
    assert baseline[0]['timeout']==3 and baseline[1]['vetoed']==2
    assert all(mem[k] is True for k in ('write_claim_verified','input_matches','new_writes_claim_matches','count_claim_matches'))
    assert mem['counts']['timeout']==307 and not any(mem['same_timestamp'].values())
    assert mem['corrected']['old_new_repeat']==227 and mem['corrected']['new_new_repeat']==5
    assert receipt['aggregate_complete'] and not receipt['discrepancies'] and receipt['scope']=='final'
    assert receipt['cycles']==list(range(17738,17750)) and receipt['before']==17737
    assert receipt['sequence']['first_count']==1 and receipt['files']['First.json']==g['FIRST']
    rows=[]
    for cycle in receipt['cycles']:
        name=f'screens/{cycle}.json'
        row=json.loads(fixed(op/name,receipt['files'][name]))
        assert cycle==row['cycle']
        rows.append(row)
    assert rows[0]['at']==first['published'] and rows[0]['cycle']==first['cycle']
    assert rows[0]['counts']['now_ms']>first['counts']['now_ms']
    assert all(first['counts'][k]==rows[0]['counts'][k] for k in first['counts'] if k!='now_ms')
    assert all(first[k]==rows[0][k] for k in ('skipped','failed'))
    assert first['approved']==rows[0]['row_counts']['approved']
    assert all(a['at']<b['at'] for a,b in zip(rows,rows[1:]))
    labels=Counter()
    states=[]
    agg=Counter()
    for row in rows:
        c=row['counts']
        votes=row['row_counts']
        verdict=g['assess'](c)
        assert verdict['state']==row['gate'] and row['technical_pass'] is verdict['technical_pass']
        assert c['requested']+row['skipped']==c['candidates'] and c['complete']+row['failed']==c['requested']
        assert row['at']<=c['now_ms']/1000 and row['projected'] is True
        assert sum(row['label_totals'].values())==c['candidates']
        labels.update(row['label_totals'])
        states.append((row['cycle'],approved_labels[row['gate']]))
        for key in ('candidates','reports','omissions','requested','complete'):
            agg[key]+=c[key]
        for key in ('skipped','failed'):
            agg[key]+=row[key]
        for key in ('approved','entered','ballots','matched','reference'):
            agg[key]+=votes[key]
        agg['unmatched']+=c['candidates']-votes['matched']
    assert dict(agg)==receipt['totals']
    assert labels==dict(safety=21,recency=1,entry_split_refused=9)
    assert agg['reference']==agg['candidates']==31 and agg['ballots']==372
    assert not agg['entered'] and not agg['approved'] and not agg['complete']
    assert all(row['counts']['workers']==12 for row in rows)
    counts=[r['counts'] for r in rows]
    result=dict(agg)
    result.update({'pass':sum(r['technical_pass'] for r in rows),
        'later':sum(r['technical_pass'] for r in rows[1:]),
        'pairs':agg['complete'],'states':states,'observed':len(rows),
        'full_worker_slots':sum(c['workers']==12 for c in counts),
        'stale':sum(bool(c['complete'] and c['fresh_until_ms']<c['now_ms']) for c in counts),
        'outage':sum(c['risk_outage'] for c in counts),
        'end':instant(rows[-1]['at']),'observed_end':instant(counts[-1]['now_ms']/1000)})
    return result


def compile_report():
    out=totals()
    page=g['render'](w['section'](out))
    changes=[
     ('The first scan after release received all three reports. <strong>No candidate reached a price check.</strong>',
      'Across 12 scans after release, Pip checked 9 of 31 candidates. <strong>No check produced both prices.</strong>'),
     ('A label can carry over from an earlier review.', 'No labels carried over in this sample.'),
     ('<h3 id="first-label">First scan after release</h3>','<h3 id="first-label">First scan after release · Operator record</h3>'),
     ('<p>Last scan published','<p>Dashboard · Last scan published'),
     ('<p class="note">The first cycle is included once in 12. Later scans cover the remaining 11. All 12 scans were recorded.</p>',
      '<p class="note">The first cycle is included once in 12. Later scans cover the remaining 11. Pip recorded 372 votes and no entries.</p>'),
     ('</style>',"""#window .lead p{max-width:68%;text-align:right}
.watch{padding-right:10px}#window .stats dd{color:var(--ink)}
.intro p{max-width:none;text-wrap:pretty}h1 span{white-space:nowrap}
@media(max-width:435px){#window .marker{grid-template-columns:repeat(4,minmax(0,1fr))}}
@media(max-width:760px){#window .lead p{max-width:none;text-align:left}.watch{padding-right:0}}
@media(max-width:520px){.when p [data-first]{display:inline}.when p>span{white-space:nowrap}.when p{font-size:12.5px}}
</style>""")]
    for old,new in changes:
        page=g['replace'](page,old,new)
    assert load('precision/boundary.py')['check_binding'](page)
    return page


if __name__=='__main__':
    page=compile_report()
    with (HERE/'PriceChecks.html').open('x',encoding='utf8',newline='\n') as out:
        out.write(page)
    print('PASS public aggregate and frozen source verification')
