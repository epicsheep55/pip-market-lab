"""Check each published page against only the observations that were available at the time."""
from pathlib import Path
from decimal import Decimal as D
import runpy,json
HERE=Path(__file__).resolve().parent
B=runpy.run_path(str(HERE/'build.py'))
FR=B['OP']/'paper/forward'
Q=runpy.run_path(str(FR/'proof.py'))
S=Q['S']
need,load,digest=B['need'],B['load'],B['digest']
def check(rel):
    saved=load(rel/'Published.json')
    old=load(rel/'Evidence.json')
    raw=(rel/'Roadmap.html').read_bytes()
    need(digest(raw)==saved['sha256'] and B['make'](old,saved['full'])==raw,'Page differs from the model')
    verify=B['validate'](raw)
    need(all(saved.get(k)==v for k,v in verify.items()),'Anchor proof changed')
    slots=old['sha256_by_slot']
    data={}
    for k,value in slots.items():
        p=FR/(k+'.json')
        need(k in S['R']['SLOTS']and digest(p.read_bytes())==value,'Snapshot changed')
        doc=S['M']['decode'](p.read_bytes())
        need(doc['protocol']==digest((FR/'Frozen.json').read_bytes()),'Protocol changed')
        data[k]=None if 'unavailable'in doc else S['R']['confirm'](doc,k)
    proof=Q['verify'](data)
    score=S['score'](data)
    main=score['groups']['fixed']['costs'][1]
    actual=[old[k]for k in ['stock_reads','complete_intervals','news_pairs','news_openings','reference_priced',
                              'positive_at_5bps','net_if_priced']]
    need(actual==[len(proof['observed_slots']),sum(x['interval_valid']for x in score['pairs']),score['matched_news_pairs'],
                  len(proof['selection_checks']),main['n'],main['positive'],main['net_of_priced']],'Counts changed')
    need(old['orders']==proof['orders']==score['orders']==0 and old['gates']==[[1,4],[0,1],[0,1],[0,100],[0,4],None],'Boundaries')
    cutoff=old['clock']
    if 'later' in old:
        need(old['later']['asof']>cutoff and old['later']['orders']==0,'Later study chronology')
        cutoff=old['later']['asof']
    if 'progress31' in old:
        item=old['progress31']
        need(item['id']==rel.name and item['asof']>cutoff and item['orders']==0,'Observation edition')
        cutoff=item['asof']
    return dict(cutoff=cutoff,base=saved['base'],sha256=saved['sha256'],comparisons=actual[:4],links=verify['links'],
                priced=main['n'],positive=main['positive'],orders=0)
def verify():
    releases=sorted((check(p.parent)for p in HERE.glob('*/Published.json')),key=lambda x:x['cutoff'])
    need(bool(releases),'No publication')
    previous=B['ORIGINAL']
    for r in releases:
        need(r['base']==previous,'Gap in saved releases')
        previous=r['sha256']
    need(previous==digest(B['OUT'].read_bytes()),'Reviewed page has changed')
    return {'original':B['ORIGINAL'],'releases':releases,'verified_current':previous,'orders':0}
if __name__=='__main__':print(json.dumps(verify(),sort_keys=True,indent=2))
