"""Independent replay on the delivered public fields, with the Python standard library."""
import csv,hashlib,io,json,sys
from collections import Counter
from pathlib import Path
NAMES=('ORCA','RENDER','HNT','JTO','KMNO','DRIFT','IO','MOBILE')
def require(test):
    if not test:raise ValueError('Evidence changed or incomplete')
def h(b):return hashlib.sha256(b).hexdigest()
def rows(d):
    x=[('project','pair_counterpart','reported_depth_usd','reported_locked_pct',
        'largest_owner_pct','top_ten_pct','depth_test','lock_test','ownership_test','passes_these_three')]
    for asset in NAMES:
        project=d[asset]
        for v in project.get('report',{}).get('pools',[]):
            x.append((asset,v['asset'],v['depth'],v['locked_pct'],v['largest'],v['top10'],
                v['liquid'],v['lock'],v['owners'],all(v[k]is True for k in ('liquid','lock','owners'))))
    z=io.StringIO()
    csv.writer(z).writerows(x)
    return z.getvalue().encode('utf-8-sig')
def verify(files):
    pairs=json.loads(files['Coverage.json'])
    require(set(pairs)==set(NAMES)and pairs['KMNO']==dict(state='not linked'))
    counts=Counter();per=Counter()
    for name,rec in pairs.items():
        if rec.get('state')=='not linked':continue
        raw,bank,tally=rec['report'],rec['mint'],rec['out']
        require(rec['state']=='observed' and tally['overlap']and tally['same'])
        require(bank['program']==raw['program']and bank['unit_match'])
        require(bank['authority']==raw['authority']and bank['freeze']==raw['freeze'])
        require(raw['duplicates']==raw['invalid']==0)
        require(tally['mint_pass']==all((bank['supported'],raw['vendor'],raw['authority'],raw['freeze'])))
        require(not tally['matched']and tally['both_sides']==0)
        require(len(raw['pools'])==tally['reported_pools']and len(raw['pools'])<=raw['listed'])
        counts['tokens']+=1
        counts['clear']+=int(tally['mint_pass'])
        for v in raw['pools']:
            require(v['matched'] and v['asset']in('USDC','WSOL'))
            require(v['liquid']==(v['depth']>=25000))
            amount=v['locked_pct'];require(v['lock']is (None if amount is None else 99<=amount<=100))
            require(0<v['largest']<=v['top10']<=min(100,10*v['largest']+.000001))
            require(v['owners']==(v['largest']<=10 and v['top10']<=40))
            require(v['owners']==raw['owners'])
            counts['markets']+=1
            counts[v['asset']]+=1
            counts['deep']+=v['liquid']
            counts['locked']+=v['lock']is True
            counts['unknown']+=v['lock']is None
            counts['both']+=bool(v['liquid']and v['lock'])
            if v['liquid']:require(v['lock']is False)
            per[name]+=1
    require(dict(counts)=={'tokens':7,'clear':3,'markets':398,'USDC':164,'WSOL':234,
                            'deep':8,'locked':6,'unknown':16,'both':0})
    require(rows(pairs)==files['Pools.csv'])
    before=json.loads(files['pre-repair.json'])
    require([(x['cycles'],x['usable'],x['too_large'],x['only_too_large'])for x in before]==
            [(720,1519,17,3),(720,1556,134,38)])
    require(before[1]['missing']==134 and before[1]['vote_totals']==[[1,134]]and before[1]['distinct_large']==1)
    require(h(files['oversize-check.json'])=='587163d18db6138da3cec311db58dc461d6dae8598dfb2bae4c12c2769125b6f')
    require(h(files['size-review.json'])=='022b4221375552ea3bcdc0fd1cc9c9952c92e89307b1543a977db55777352381')
    trial=json.loads(files['size-review.json']);original=json.loads(files['oversize-check.json'])
    require(trial['status']=='OK'and trial['quote_pool_matches']==1 and trial['listed_pools']==original['quantity']==1443)
    require(original['size']==2932270 and 2_000_000<trial['canonical_bytes']<4_000_000)
    require(json.loads(files['Report-suite.json'])['tests']==2166)
    require(h(files['sequence.json'])=='1d91344bef31df1199211c983fbb77da0ee85fbcfd6bf2b75c8ed53d17b2baa5')
    series=json.loads(files['sequence.json'])
    require(series['entry_chart']==80 and series['skipped']==series['n']==134 and series['priced']==0)
    require(h(files['Strict-samples.json'])=='17b52cf7dba471ea60c4aa98996ec6ac5ffa896cf1ccda7546260d3ec529f329')
    samples=json.loads(files['Strict-samples.json'])['results']
    require(set(samples)=={'JUP','RAY','PYTH'})
    require(all(v['decoded']and v['exceed_ten']==v['compared']for v in samples.values()))
    require(sum(v['compared']for v in samples.values())==391)
    require(sum(v['old_cap_too_small']for v in samples.values())==1)
    require(json.loads(files['Strict-suite.json'])==dict(status='OK',tests=2171,version='c3828c200831b3bb004cf6b696b9d9c24e351b41153ee65ac00252d08a05b0a8'))
    return dict(counts)
if __name__=='__main__':
    here=Path(__file__).resolve().parent
    manifest=json.loads((here/'Hashes.json').read_bytes())
    base={}
    for k,code in manifest.items():
        p=here/k
        require(p.parent==here and p.resolve()==p and p.is_file() and p.stat().st_size<=1000000)
        b=p.read_bytes();require(h(b)==code);base[k]=b
    print(verify(base))
    print('Verified',len(base),'files')
