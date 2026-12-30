"""Compare only saved observations, not a claim about unsaved exchange packets."""
from pathlib import Path
import json
from collections import Counter,defaultdict
P=Path(__file__).resolve().parent.parent.parent/'pip-market-qa'
def data(path):return json.loads(path.read_bytes())
def audit():
    packets=[P/'recorded.json']+sorted(P.glob('sample-??.json'))
    seen={};counts=Counter();times={};conflicts=[];unique=set()
    for file in sorted(packets,key=lambda p:data(p)['as_of']):
        snap=data(file);now=snap['as_of']
        assert snap['research'] is True and snap['trading'] is False
        for team in snap['teams']:
            for row in team['rows']:
                s=row['symbol'];t=row['at'];key=(s,t)
                q=tuple(row[n]for n in ('price','bid','ask','bid_size','ask_size','volume','trades','high','low','vwap','pct24','min_order'))
                counts['saved_rows']+=1
                if key in seen:
                    counts['repeated_keys']+=1
                    if seen[key]!=q:conflicts.append([file.name,s,t])
                if times.get(s,0)>t: counts['out_of_order']+=1
                times[s]=max(t,times.get(s,0));seen[key]=q
                if now-t>120 or t>now:counts['stale_or_future']+=1
                if row['passed']:
                    counts['green']+=1
                    if row['yes']<10 or row['vetoes'] or row['waiting']:counts['inconsistent']+=1
    raw=data(P/'eight-response-0.json')['data']
    pair_keys=Counter((r['symbol'],r['closeTime'])for r in raw)
    marks={}
    for doc in sorted(P.glob('check-*.json')):
        if doc.stem.startswith('check-synthetic'):continue
        for item in data(doc).get('events',[]):
            if item['state']!='measured':continue
            k=(item['symbol'],item['mark'])
            if k in marks and marks[k]!=item['bid']:counts['changed_marks']+=1
            marks[k]=item['bid']
    return {'saved_snapshots':len(packets),'saved_rows':counts['saved_rows'],'unique_keys':len(seen),
            'repeated_keys':counts['repeated_keys'],'changes_at_same_time':len(conflicts),'backwards':counts['out_of_order'],
            'stale_or_future':counts['stale_or_future'],'positive_panels':counts['green'],'inconsistent':counts['inconsistent'],
            'raw_tickers':len(raw),'raw_duplicates':sum(v-1 for v in pair_keys.values()),
            'marks':len(marks),'conflicting_later_bids':counts['changed_marks'],
            'scope':'Only archived public dashboard rows and one public ticker response. Earlier discarded or unseen inputs cannot be inferred.'}
if __name__=='__main__':print(json.dumps(audit(),indent=2))
