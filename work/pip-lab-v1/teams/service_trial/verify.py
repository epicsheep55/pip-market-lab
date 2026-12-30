"""Read-only integrity, calculation, extra omission and practice page checks."""
import re
import sys
import json
import subprocess
from datetime import datetime
from html.parser import HTMLParser
from collections import Counter
from urllib.parse import unquote
from grade import BASE, load, read, grade, check, sha, time_costs
from receipt import record
from coverage.check import run, test_input, DAY14, DAY15
from practice import build, money

class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags=Counter()
        self.ids=set()
        self.links=[]
        self.frames=[]
        self.answers=Counter()
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        check('src' not in a and tag not in ('form','script','iframe'), 'External or active content')
        self.tags[tag]+=1
        if tag not in ('meta','br','hr','link','input','img'):
            self.frames.append(tag)
        if tag=='details':
            check('open' not in a,'Exposed answer')
        if tag=='div' and a.get('class','').startswith('answer '):
            check('details' in self.frames,'Answer outside disclosure')
            self.answers[a['class'].split()[1]]+=1
        if 'id' in a:
            check(a['id'] not in self.ids,'Duplicate anchor')
            self.ids.add(a['id'])
        if tag=='a':
            self.links.append(a['href'])
    def handle_endtag(self,tag):
        check(self.frames.pop()==tag, 'Incorrect nesting at '+tag)

def original():
    g=grade()
    check(g==load(BASE/'results/Grade.json') and g['exact']==8 and g['machine_pass'],'Original results changed')
    check(time_costs()==load(BASE/'results/Economics.json'),'Arithmetic changed')
    check(1948*205<400000<=1948*206 and (32525*784-5500000)*20<400000000<=(32526*784-5500000)*20,'Price thresholds')
    evidence=load(BASE/'setter/review/Evidence.json')
    for probe in ['post_hoc_missing_shop','buyer_instruction']:
        result=subprocess.run([sys.executable,'-B','solver/solve.py','setter/review/'+probe],cwd=BASE,
                              timeout=10,capture_output=True,text=True,check=True)
        out=json.loads(result.stdout)
        diff=[k for k,v in out.items() if v!=g['rounds']['questions'][k]['submitted']]
        check(diff==evidence[probe]['changed'] and out[diff[0]]==evidence[probe]['observed'],'Reviewer case changed')
    print('Original decisions 8/8. Two independent probes reproduced including the unsafe release.')

def coverage():
    directory=BASE/'coverage'
    receipt=load(directory/'Receipt.json')
    for name,h in receipt['files'].items():
        check(sha(directory/name)==h,'Coverage change '+name)
    lock=load(directory/'Lock.json')
    results=load(directory/'Results.json')
    check(datetime.fromisoformat(lock['utc'])<datetime.fromisoformat(results['utc'])<datetime.fromisoformat(receipt['utc']), 'Coverage chronology')
    tests=run()
    check(tests==results['tests'] and len(tests)==7 and all(r['matched'] for r in tests.values()),'Revised cases')
    # Extra reviewer challenge, outside both scores. Omit one line in all sources on an active date.
    e=[x for x in read(BASE/'buyer','events') if x['shop']=='Reed' and x['event_id']!='102']
    c=[dict(x,collected_cents='3725') if x['date']==DAY14 else x for x in read(BASE/'buyer','register') if x['shop']=='Reed']
    report=next(x for x in read(BASE/'buyer','reports') if x['shop']=='Reed')
    check(test_input(dict(report,reported_cents='4070'),e,c,set())==('ok',4330) and 5265-4330==935,'Residual risk changed')
    check(test_input(report,[x for x in e if x['date']==DAY14],c,{DAY15})==('nonzero_control',None),'False confirmation accepted')
    print('Separate follow-up 7/7. Extra check reproduced the $9.35 omission and blocked a nonzero register on a declared idle date.')

def site():
    html=(BASE/'Practice.html').read_text(encoding='utf-8')
    check(build()==html,'Page changed')
    page=Page()
    page.feed(html)
    page.close()
    check(not page.frames and page.tags['details']==page.tags['summary']==9 and page.tags['table']==4 and page.tags['td']==154,'Page table or disclosure count')
    check(page.answers=={'hold':4,'release':4},'Answer count')
    for link in page.links:
        check(link[1:] in page.ids if link.startswith('#') else (BASE/link).is_file(),'Missing link '+link)
    for p in BASE.rglob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',p.read_text(encoding='utf-8-sig')):
            check((p.parent/unquote(link)).is_file(),'Missing note link '+link)
    check('−$40.00' in html and all('Release '+money(x) in html for x in [5265,6505,2300,119400]),'Practice amounts')
    print('Practice page checked. All 22 event rows, 9 closed disclosures, final figures, nesting and local links verified.')

if __name__=='__main__':
    check(sys.version_info[:2]==(3,12),'Use Python 3.12')
    record('check')
    original()
    coverage()
    site()
    entries=(BASE/'Hashes.sha256').read_text(encoding='utf-8').splitlines()
    for entry in entries:
        digest,path=entry.split('  ',1)
        check(sha(BASE/path)==digest,'Archive change '+path)
    print(len(entries),'archive hashes verified.')
