"""Check timing of the optional manual article audit. No calls, backfills or trading."""
from pathlib import Path
from datetime import datetime,timedelta,timezone
import hashlib,json,sys

HERE=Path(__file__).resolve().parent
FWD=HERE.parent/'forward'
UTC=timezone.utc
def require(condition,title):
    if not condition:raise ValueError(title)
def date(s):
    if ' UTC' in s:return datetime.strptime(s,'%Y-%m-%d %H:%M UTC' if s.count(':')==1 else '%Y-%m-%d %H:%M:%S UTC').replace(tzinfo=UTC)
    require(s.endswith('Z'),'UTC expected')
    return datetime.fromisoformat(s)
def get(p,source):
    data=p.read_bytes()
    source[p.parent.name+'/'+p.name]=hashlib.sha256(data).hexdigest()
    return json.loads(data)
def verify(doc,opening,tag):
    require(doc['method']=='Alpaca Paper Trading get_news' and doc['research_only'] is True and doc['orders']==0
            and doc['scope']==tag,'Scope')
    rows=doc['rows'];start=date(doc['started']);end=date(doc['observed'])
    limit=50 if opening else 5
    req={'limit':limit,'sort':'desc','include_content':False}
    require(start<=end and type(doc['more'])is bool and len(rows)<=limit and (len(rows)<limit or doc['more']),'Receipt')
    info={'items':len(rows),'observed':doc['observed'],'possibly_truncated':doc['more']}
    if opening:
        require(opening['orders']==0 and opening['slot']==tag and doc['receipt']==opening['news_seen'],'Opening receipt')
        cutoff=date(opening['news_seen'])
        floor=cutoff.replace(microsecond=0)
        req.update(symbols=','.join(opening['symbols']),start=opening['news_start'],end=floor.isoformat().replace('+00:00','Z'))
        require(len(set(opening['symbols']))==21 and start-cutoff>=timedelta(minutes=16),'Recheck too early')
        info.update(original_items=len(opening['news_page']['news']),original_may_be_partial=opening['news_page']['more'],
                    seconds_elapsed_at_least=int((start-cutoff).total_seconds()),after_original=0,
                    publication_outside=0,unmatched=0)
    else:
        require(doc['receipt']is None,'General query')
        info.update(ages_seconds=[],publishers=[])
    require(doc['request']==req,'Different query')
    for row in rows:
        fields={'created','revised','source'}|({'names'}if opening else set())
        require(set(row)==fields,'Unexpected fields')
        created,revised=date(row['created']),date(row['revised'])
        require(created<=revised<=end+timedelta(seconds=1),'Bad article time')
        if opening:
            if revised>cutoff:info['after_original']+=1
            if not date(req['start'])<=created<=floor:info['publication_outside']+=1
            if not set(row['names']or[]).intersection(opening['symbols']):info['unmatched']+=1
        else:
            info['ages_seconds'].append(int((end-created).total_seconds()))
            info['publishers'].append(row['source'])
    return info
def audit(final=False):
    source={};out={}
    missing=[]
    for tag in ('fresh','a1','b1','c1'):
        name=HERE/(tag+'.json')
        if tag=='c1' and final and not (FWD/'c1.json').exists():
            require(not name.exists()and not (FWD/'c1.started').exists()and(FWD/'Gap.md').is_file(),'Undocumented gap')
            missing.append(tag)
            continue
        if not name.exists():
            require(not final and tag!='fresh','Missing audit')
            continue
        old=None if tag=='fresh'else get(FWD/(tag+'.json'),source)
        out[tag]=verify(get(name,source),old,tag)
    return dict(audit=out,missing_openings=missing,orders=0,research_only=True,sources=source,changed_selection=False)
if __name__=='__main__':
    require(sys.argv[1:] in ([],['final']),'Stage')
    print(json.dumps(audit(len(sys.argv)>1),sort_keys=True,indent=2))
