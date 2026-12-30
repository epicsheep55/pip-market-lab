"""Cross-check both local calculations and publication files without accessing the network."""
from pathlib import Path
import hashlib,json,re,sys
from urllib.parse import unquote
assert sys.version_info[:2]==(3,12) and __debug__ and sys.argv[1:] in (['record'],['check'])
here=Path(__file__).resolve().parent
def load(p):return json.loads((here/p).read_bytes())
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
e=load('Evidence.json')
m=e['historical']['modes']
s=m['seller']['bp']['10']
review=load('review/Supplement.json')
rp=load('review/Passive.json')
follow=load('Supplement.json')['results']
checks=[]
def eq(left,right,field):
    assert left==right,(field,left,right)
    checks.append(field)
eq(len(e['hurdles']),160,'all scenarios')
eq(m['seller']['bp']['50']['scenarios']['21000']['event'],review['history']['as_recorded_event_microdollars'],'original 18')
eq(s['bounds']['less_best_plus_failure']['last'],review['history']['last_positive_lamports'],'stressed ceiling')
for row in review['history']['network_cost_cases']:
    f=str(row['lamports_each'])
    if f in s['scenarios']:
        c=s['scenarios'][f]
        for x,y in [('event','all_net'),('less_best','without_best'),('charged_failure_less_best','stressed')]:
            eq(c[x],row[y],f+' '+x)
    else:
        attr='at' if f=='13581' else 'at_next'
        eq(s['bounds']['less_best_plus_failure'][attr],row['stressed'],'ceiling '+attr)
for r in e['example']:
    if r['lamports']!=5000:continue
    other=review['hypothetical']
    label=r['buy']
    eq(r['lot'],other[label+'_lamports'],label+' bought')
    for k in ('minimum','expected'):
        eq(r['sale_'+k],other['sales'][str(r['lot'])][k+'_micro_usdc'],label+' sale '+k)
for k,t in [('opening','starts'),('later','later')]:
    eq([r[k] for r in e['archived']['blocks']],[v or 'missing' for v in review['coverage'][t]],'WSOL '+k)
for k,t in [('all','max_fee_seller_beats_passive'),('omit_highest','max_fee_without_best')]:
    eq(follow[k]['bounds']['vs_passive']['last'],rp[t],'passive '+k)
    for r in follow[k]['examples']:
        fee=str(r['f'])
        if fee in rp['marked_microdollars']:
            v=rp['marked_microdollars'][fee]
            eq(r['passive'],v['passive'],k+' passive '+fee)
            eq(r['active'],v['seller' if k=='all' else 'except_best'],k+' active '+fee)
links=0
files={}
for path in sorted(here.rglob('*')):
    if not path.is_file() or path.name=='Agreement.json':continue
    files[path.relative_to(here).as_posix()]=digest(path)
    if path.suffix=='.md':
        for href in re.findall(r'\]\(([^)]*)\)',path.read_text(encoding='utf8')):
            if href.startswith(('https://','#')):continue
            p=(path.parent/unquote(href.split('#')[0])).resolve()
            assert p.is_file() or p==here/'Agreement.json',(path,href)
            links+=1
summary=dict(local_links=links,matched=len(checks),fields=checks,files=files,scope='same receipts, independent arithmetic, no new fills')
data=(json.dumps(summary,sort_keys=True,indent=2)+'\n').encode('ascii')
out=here/'Agreement.json'
if sys.argv[1:]==['record']:
    with out.open('xb') as f:f.write(data)
assert out.read_bytes()==data
print(len(checks),'comparisons,',links,'local links,',len(files),'files verified.',digest(out))
