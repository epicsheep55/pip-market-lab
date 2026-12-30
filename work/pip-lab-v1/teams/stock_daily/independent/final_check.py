"""Check the published numbers, source identities and local paths, read-only after release."""
from pathlib import Path
import re
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from extra import *


def fmt(v):
    return f'{D(v):,.2f}'


def main():
    run_check()
    daily=open_doc(ROOT/'Daily.json','5a51223193902976c465e346719eb93a78b0af87d85168c827967dc3db4baa0f')
    risk=open_doc(ROOT/'DailyRisk.json','558ebf20dfdaeee305a4c0ce1e42465f7ffb567681a26ca8f265f9a7f91525d7')
    doc=ROOT/'Review.md'
    need(digest(doc.read_bytes())=='d04a12132c9c64c8a0e2c3ae77a216b40a5b9b3e7b7592fb7ede044a316b0a0d','narrative')
    prose=doc.read_text(encoding='utf8')
    total=0
    for f in ROOT.glob('*.md'):
        for href in re.findall(r'\]\(([^)]+)\)',f.read_text(encoding='utf8')):
            target=(f.parent/href).resolve()
            need(target.is_relative_to(LAB) and target.is_file(),href)
            total+=1
    outcomes=daily['summary']
    for mode in ('breadth','trend','passive','cash'):
        k='standard/'+mode
        o=outcomes[k]
        f=o['all']
        p=risk['outcomes'][k]
        values=['$'+fmt(o['first']['net']),'$'+fmt(f['value']),str(f['income_months']),
                str(f['sales']),fmt(p['monthly']['percent']['decline'])+'%',
                fmt(p['daily']['percent']['decline'])+'%']
        if mode=='cash':
            values=['$0','$40,000','0','0','0%','0%']
            need(f['net']=='0.000000000000' and f['sales']==0 and f['income_months']==0,'idle')
        need(' | '.join(values)+' |' in prose,k)
    for o in outcomes.values():
        need(len(o['rolling'])==114 and max(D(v['net']) for v in o['rolling'])<48000,'target')
    v=[outcomes['standard/breadth']['all']['per_month'],
       outcomes['standard/passive']['all']['per_month'],
       outcomes['standard/breadth']['next']['net'],
       outcomes['stress/breadth']['all']['value'], outcomes['standard/omit_best']['all']['value']]
    for candidate in ('standard/breadth','standard/passive'):
        v.append(max(D(z['net']) for z in outcomes[candidate]['rolling']))
        v.append(risk['outcomes'][candidate]['daily']['dollars']['decline'])
    need(all('$'+fmt(x) in prose for x in v),'supporting figures')
    m1=open_doc(ROOT/'DailyMatch.json','aa0000313baee13302b7a9ded1b4ce7856154614206b7377d412f9cf48f558f0')
    m2=open_doc(ROOT/'DailyRiskMatch.json','50e22312277176b7efa9f610d937ad993562518b82b4e6df56655ff4ee30867b')
    m3=open_doc(ROOT/'SummaryMatch.json','514599cb619239617d6c475254db6d1320bd8ef0c19585b495941eb87cce0b06')
    count=m1['scan']['checked']+m1['months']['checked']+m2['checks']['drawdowns_compared']+m2['checks']['marks_compared']+m3['total']
    need(count==38435 and '38,435' in prose,'count')
    files={p.name:digest(p.read_bytes()) for p in sorted(ROOT.iterdir()) if p.is_file() and p.name!='Final.json'}
    print('release',total,len(files),save(ROOT/'Final.json',encode(dict(files=files,links=total,values=count,proof=PIN,primary=PIN2))))


if __name__=='__main__':
    main()
