"""Check the released aggregates against the order-size study. No feeds or transactions."""
from pathlib import Path
from collections import Counter
import json, hashlib, re, sys, unittest
from tape import need
D=Path(__file__).resolve().parent
LOCK='384445ad57ea7a4d36814f864d365886edf773bb9bda5f14ef89a9c56766169f'
FIRST='f61e6a3d9ace4f47e13e66e5234d3fcec202f22eb6933dadc2448f4c281fb413'
DATES=[[1798307100,1798345500],[1798345500,1798383900]]
COMPLETE={'accepted','cost','full_impact','other_complete'}
ENTRY={'unsupported_entry','overlap_entry','impact_entry'}
SKIPPED={'skip_safety','skip_sale'}
def grab(path):
    need(path.resolve()==path and path.is_file()and path.stat().st_size<1000000,'file')
    return path.read_bytes()
def sha(b):
    return hashlib.sha256(b).hexdigest()
def digest(path):return sha(grab(path))
def encode(o):return (json.dumps(o,indent=2,sort_keys=True,allow_nan=False)+'\n').encode()
def obj(rows):
    need(len(set(k for k,v in rows))==len(rows),'duplicate key')
    return dict(rows)
def error(*a):raise ValueError('invalid number')
def load(path):
    return json.loads(grab(path),object_pairs_hook=obj,parse_constant=error)
def count(n):
    need(type(n)is int and 0<=n<=10**7,'count')
    return n
def dist(data):
    need(type(data)is dict,'counts')
    for k,i in data.items():
        need(re.fullmatch('[a-z_]{1,32}',k)and count(i)>0,'unrecognized count')
    return Counter(data)
def area(d,labels):
    return sum(d.get(k,0)for k in labels)
def group(x,d):
    need(set(x)=={'n','tokens','continued','both','cost_or_clear','other','details'},'outcome fields')
    bins=dist(x['details'])
    n=count(x['n'])
    need(bins<=d and sum(bins.values())==n,'missed outcomes')
    need(int(n>0)<=count(x['tokens'])<=n,'token range')
    need(count(x['both'])==area(bins,COMPLETE),'complete pairs')
    need(count(x['cost_or_clear'])==bins['cost']+bins['accepted'],'accepted or cost')
    need(count(x['continued'])==area(bins,ENTRY),'entry failures')
    need(count(x['other'])+x['continued']+x['both']==n,'partition')
    return bins
def testrow(out,ticket):
    need(set(out)=={'reviews','skipped','attempts','invalid','both','matched','matched_both',
                    'one','two','unconfirmed_amounts','attempted_tokens','before'},'record')
    d=dist(out['before'])
    groups=ticket['groups']
    base=dist(groups['all']['outcome'])
    matched=dist(groups['aligned']['outcome'])
    need(matched<=base,'matched')
    m=Counter({k:v for k,v in matched.items()if k not in SKIPPED})
    need(count(ticket['total'])==count(out['reviews'])==sum(base.values()),'review count')
    need(count(out['skipped'])==area(base,SKIPPED),'prerequisite')
    need(d==Counter({k:v for k,v in base.items()if k not in SKIPPED}),'attempt outcomes')
    n=count(out['attempts'])
    need(sum(d.values())==n and n+out['skipped']==out['reviews'],'attempt count')
    need(count(out['unconfirmed_amounts'])<=count(out['invalid'])<=n,'input issues')
    need(int(n>0)<=count(out['attempted_tokens'])<=n,'mint count')
    need(count(out['both'])==area(d,COMPLETE),'total price pairs')
    need(m<=d and count(out['matched'])==sum(m.values())and count(out['matched_both'])==area(m,COMPLETE),'subset of attempts')
    for method in ('one','two'):
        z=out[method]
        need(set(z)=={'count','matches','without_largest'},'policy')
        g=z['count']
        lost=group(g,d)
        overlap=group(z['matches'],m)
        need(overlap<=lost and lost-overlap<=d-m,'membership')
        need(z['matches']['tokens']<=g['tokens']<=out['attempted_tokens'],'group sizes')
        need(g['n']<=n-out['invalid'],'invalid attempted')
        top=g['n']-count(z['without_largest'])
        if g['tokens']:
            need(top*g['tokens']>=g['n'] and top<=g['n']-g['tokens']+1,'largest')
        else:need(top==0,'empty')
def add(Ds):
    if all(type(d)is int for d in Ds):return sum(Ds)
    keys=set().union(*(set(d)for d in Ds))
    return {k:add([d.get(k,0)for d in Ds])for k in sorted(keys)}
def summary(through,folder=D):
    need(through in ('a','b'),'period')
    seal=load(D/'Defer.json')
    need(digest(D/'Defer.json')==LOCK and DATES[1][0]<seal['at']<DATES[1][1],'plan')
    for file,check in seal['files'].items():
        if file=='ticket':continue
        n='count.source.txt'if file=='count.py'and folder==D else file
        need(digest(D/n)==check,'method')
    blocks=[]
    for i,letter in enumerate('a'if through=='a'else'ab'):
        p=D/('period-'+letter+'.json')
        k=folder/('ticket-'+letter+'.json')
        if i==0:need(digest(p)==FIRST,'first receipt')
        r=load(p);t=load(k)
        need(t['design']==seal['files']['ticket'] and r['source']==digest(k)and r['pin']==LOCK,'source')
        need(r['period']==letter==t['period'],'wrong period')
        need(set(r)=={'pin','period','stats','source'},'receipt')
        testrow(r['stats'],t)
        blocks.append(dict(key=letter,span=DATES[i],sha=digest(p),reference=digest(k),stats=r['stats']))
    need(len({b['reference']for b in blocks})==len(blocks),'duplicate periods')
    whole=add([b['stats']for b in blocks])
    return dict(through=through,blocks=blocks,overall=whole,pin=LOCK,locked=seal['at'])
def check():
    names=set()
    for row in grab(D/'SHA256SUMS.txt').decode('ascii').splitlines():
        h,f=row.split('  ',1)
        need(re.fullmatch('[A-Za-z0-9_-]+(?:[.][a-z]+){1,2}',f)and f not in names,'filename')
        need(digest(D/f)==h,'modified '+f)
        names.add(f)
    doc=load(D/'Deferrals.json')
    expected={'Deferrals.json','audit.py','tape.py','test_tape.py','test_audit.py','Defer.json',
              'count.source.txt','Design.md','ticket-a.json','period-a.json'}
    if doc['through']=='b':expected.update(['period-b.json','ticket-b.json'])
    need(names==expected and not (doc['through']=='a'and(D/'period-b.json').exists()),'inventory')
    need(encode(summary(doc['through']))==grab(D/'Deferrals.json'),'disagreement')
    import test_tape,test_audit
    suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(m)for m in [test_tape,test_audit])
    result=unittest.TextTestRunner(verbosity=0).run(suite)
    need(result.wasSuccessful(),'test failed')
    print('Verified',len(names),'files and',result.testsRun,'tests')
    print('Attempts',doc['overall']['attempts'],'missed pairs',doc['overall']['two']['count']['both'])
if __name__=='__main__':check()
