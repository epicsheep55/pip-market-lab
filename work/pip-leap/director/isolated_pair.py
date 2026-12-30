"""Sparse, explicitly released Depth pair checker. Never invent intervening captures."""
from pathlib import Path
from hashlib import sha256
from collections import Counter
import json
from depth_contract import bind, scheduled
from score_reconcile import audit
from affordability_check import one_start,count_cases,spot
from attribution_read import verify,exact,BASIS,TERMS

BASE=Path(__file__).resolve().parent
DATA=BASE.parent/'architecture'
FIRST='c19f00c4041ef34b156a0a9b9cc65b1b0ce0ec8dbbdfb66dd5fb4ac52b8945b9'

def get(path,digest):
    assert type(digest)is str and len(digest)==64
    raw=path.read_bytes()
    assert sha256(raw).hexdigest()==digest
    return raw

def score(index,opening,ending,result_sha):
    assert index in (3,8,9)
    source=[('1a',FIRST),(str(index)+'a',opening),(str(index)+'b',ending)]
    permitted=[(key,h,get(DATA/'depth'/'normalized'/(key+'.json'),h)) for key,h in source]
    data,hashes=bind(permitted)
    for k,frame in data.items():
        if frame['clock'] is not None:
            assert -60<=frame['clock']-scheduled(k)<92
    raw=get(DATA/'depth'/'scores'/f'{index}.json',result_sha)
    review=audit(raw,result_sha,permitted,index)
    tickets=one_start(index,data)
    return review,data,tickets

def inspect(index,opening,ending,result_sha,budget_sha=None):
    record,frames,tickets=score(index,opening,ending,result_sha)
    result={'depth_score':record,'affordability_counts':count_cases(tickets),
            'coverage':'This is one pair, never a filled gap or a resumed carry chain.'}
    if not budget_sha:
        result['affordability_counts'].pop('outcomes')
        return result
    raw=get(DATA/'affordability'/f'run-{index}'/'Cost.json',budget_sha)
    data=json.loads(raw)
    selected=[a for a in data['openings'] if a['index']==index]
    assert len(selected)==1
    header=selected[0]
    for label,side,mark in [('a','first','begin'),('b','second','end')]:
        frame=frames[str(index)+label]
        assert header[side+'_slot']==frame['bank'] and header[side+'_time']==frame['clock']
        q=spot(frame)
        assert (None if q is None else 1000*q)==(None if header[mark] is None else exact(header[mark]))
    ext={(r['asset'],r['style'],r['case']):r for r in data['rows'] if r['index']==index}
    assert set(ext)==set(TERMS) and len(ext)==18==len(tickets)==sum(r['index']==index for r in data['rows'])
    bydep={v:k for k,v in BASIS.items()}
    totals=Counter()
    for record in tickets:
        asset=record['coin']
        style='bridge' if record['via'] else 'direct'
        case=bydep[record['deposit']]
        expected=ext.pop((asset,style,case))
        entry=record['ticket']
        assert entry['stake']==expected.get('size')
        if entry['stake'] is not None:
            fixed=header['accounts'][case]
            assert fixed['adjusted']==entry['stake']
            assert fixed['maximum']==entry['maximum']
            assert fixed['within'] is entry['original_fits']
            assert exact(fixed['reserve'])==entry['locked_micro']
            assert exact(fixed['open_fee'])==entry['first_fee']
            totals['verified_ticket_rows']+=1
        for theirs,mine in [('original','original'),('leg','resized')]:
            if record[mine] is None:continue
            leg=expected.get(theirs) or {}
            assert record[mine]['lot']==leg.get('quantity')
            assert record[mine]['sale']==leg.get('sale')
            totals['quantity_and_sale_checks']+=1
        mine=record['result']
        assert (mine['state']=='measured')==(expected['state']=='complete')
        if mine['state']!='measured':
            assert expected.get('outcome') is None
            totals['unpriced_rows']+=1
            continue
        obs=expected['outcome']
        expense=mine['expenses']
        assert mine['net']==exact(obs['after_deposit'])
        assert mine['net']+expense['retained_deposit']==exact(obs['after_fees'])
        assert expense['closing_fee']==exact(obs['exit_fee'])
        assert expense['strict_gain']==obs['break_even']
        totals['verified_outcomes']+=1
    assert not ext
    result['cost_hash']=budget_sha
    result['checked']=dict(totals)
    # No carry inference is made from sparse depth. Only an explicitly supplied
    # released Entry document with full scheduled records can undergo this check.
    if {h['index'] for h in data['openings']}>=set(range(3,index+1)):
        report=verify(raw,budget_sha,index)
        if index>3:
            prior=json.loads((BASE/'attribution-3.json').read_bytes())
            assert report['links']['3']==prior['links']['3']
        result['attribution_complete_chains']=report['complete_chains']
        result['independent_resets']=report['reset_counts']
        result['attribution_linkage']=report['links']
        result['first_unconfirmed']=Counter(str(x['carry']['failed_at']) for x in report['results'].values())
    return result
