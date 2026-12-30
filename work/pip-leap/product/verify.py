"""Read-only checks for the single-file report. Uses no browser, network or app."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal as D
from html.parser import HTMLParser
from json import dumps,loads
from statistics import mean,median
from hashlib import sha256
from base64 import b64encode
import re
import build as b

def check(ok,msg):
    if not ok:
        raise AssertionError(msg)

class Reader(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags=[]
        self.keys=set()
        self.refs=[]
        self.cases=[]
        self.tables=[]
        self.case=None
        self.cell=False
        self.button=[]
        self.policies=[]
        self.stats=Counter()
    def handle_starttag(self,tag,attrs):
        props=dict(attrs)
        self.stats[tag]+=1
        check(tag not in ('form','base','link','iframe','object','embed','input','video','audio','source','img','applet','svg'),'Unexpected asset or form')
        check(not any(k.startswith('on') or k in ('src','srcset','action','style','poster','ping') for k in props),'Inline event or asset')
        if 'id' in props:
            key=props['id']
            check(key not in self.keys,'Repeated id')
            self.keys.add(key)
        if tag=='a':
            check(props['href'].startswith('#'),'External link')
            self.refs.append(props['href'][1:])
        if tag=='button':
            self.button.append(props['aria-pressed'])
            self.refs.append(props['aria-controls'])
            check(props['type']=='button','Unsupported control')
        if tag=='meta' and 'http-equiv' in props:
            check(props['http-equiv']=='Content-Security-Policy','Unexpected directive')
            self.policies.append(props['content'])
        if tag=='section' and props.get('class')=='case':
            self.cases.append([])
            self.case=self.cases[-1]
        if tag=='table':
            self.tables.append([])
        if tag=='tr':
            self.tables[-1].append([])
        if tag in ('td','th'):
            if tag=='th':
                check(props['scope'] in ('row','col'),'Missing scope')
            self.tables[-1][-1].append([])
            self.cell=True
        if tag not in ('meta','br','hr'):
            self.tags.append(tag)
    def handle_data(self,data):
        text=data.strip()
        if not text:
            return
        if self.cell:
            self.tables[-1][-1][-1].append(text)
        if self.case is not None:
            self.case.append(text)
    def handle_endtag(self,tag):
        check(self.tags.pop()==tag,'Mismatched '+tag)
        if tag=='section':
            self.case=None
        if tag in ('th','td'):
            self.cell=False

def parse(html):
    reader=Reader()
    reader.feed(html)
    reader.close()
    check(not reader.tags and len(reader.policies)==1 and set(reader.refs)<=reader.keys,'Unresolved references or elements')
    check(reader.stats['h1']==1 and reader.stats['caption']==2 and reader.stats['script']==reader.stats['style']==1,'Page structure')
    check(reader.button==['true','false','false'],'Default cost')
    for tag in ('style','script'):
        body=html.split('<'+tag+'>')[1].split('</'+tag+'>')[0]
        digest=b64encode(sha256(body.encode()).digest()).decode()
        check(tag+"-src 'sha256-"+digest+"'" in reader.policies[0],'Inline hash')
        check(body.count('{')==body.count('}'),'Braces')
    for key in ('default-src','form-action','base-uri'):
        check(key+" 'none'" in reader.policies[0],'CSP policy')
    check(not re.search(r'://|@import|url\s*\(|\bfetch\s*\(|XMLHttpRequest|localStorage|sessionStorage|WebSocket|sendBeacon|serviceWorker|document\.cookie|innerHTML|eval\(',html,re.I),'Network or mutable operation')
    check('class="case inactive"' not in html and '.case.inactive{display:block}' in html,'Script or print fallback')
    return reader

def price_text(x):
    return f'{x:+.3f}%'.replace('-','−')
def facts(r,src):
    rows=loads(src['check-c2.json'])['events']
    done=rows[:20]
    check(len(r.cases)==3,'Missing cost comparison')
    for case,factor in zip(r.cases,(.998,1,.995)):
        changes=[100*(row['bid']*factor/row['ask']-1) for row in done]
        check(case[1:7]==[str(sum(x>0 for x in changes))+' of 20','Positive',price_text(mean(changes)),'Average',price_text(median(changes)),'Median'],'Wrong scenario')
        check(case[7:]==['+' if x>0 else '−' if x<0 else '0' for x in changes],'Price sign strip')
    check([len(t) for t in r.tables]==[8,24],'Record count')
    for row,rec in zip(r.tables[1][1:],rows):
        check(len(row)==5 and row[0][0]+'USDT'==rec['symbol'] and row[1][0]==f"{rec['yes']}/12",'Quote identity')
        check(float(row[2][0])==rec['ask'],'Starting price')
        if rec['bid'] is None:
            check(row[4][0]=='Waiting' and row[3][0]=='—' and row[2][1]=='—','Pending state')
        else:
            check(float(row[2][1])==rec['bid'] and row[4][0]==price_text(rec['change']),'Later quote')
            check(row[3][0]==price_text(100*(rec['bid']/rec['ask']-1)),'Raw price')
    for row,rec in zip(r.tables[0][1:],b.csv(src['Reviews.csv'])):
        check(len(row)==4 and row[0]==[rec['asset'],rec['utc'][-8:]],'Replay identity')
        check(row[3][0]=='−$'+f"{-D(rec['price_model_net_usd']):.5f}",'Replay amount')
    print('Verified 3 cost cases, 60 sign cells, all 23 flags and 7 replay cases.')

def luminance(hexcode):
    rgb=[int(hexcode[i:i+2],16)/255 for i in range(0,6,2)]
    lin=lambda c:c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4
    return sum(lin(v)*w for v,w in zip(rgb,(.2126,.7152,.0722)))
def contrast():
    pairs=[('192e36','f8f6ef'),('24675f','f8f6ef'),('475c62','e9f1ec'),('ffffff','24675f'),
           ('773e24','f2e7dc'),('12574e','c8e6df'),('a6ded2','192e36'),('ebf3ee','192e36')]
    ratios=[]
    for a,c in pairs:
        low,high=sorted((luminance(a),luminance(c)))
        ratios.append((high+.05)/(low+.05))
    check(min(ratios)>4.5,'Contrast')
    print(f'Minimum computed contrast across {len(pairs)} text pairs {min(ratios):.2f} to 1.')

def reject_bad_inputs(src):
    for index,key,value in ((0,'minimum',.8),(0,'bid',.77),(0,'mark',1),(0,'yes',9),(21,'change',0)):
        bad=deepcopy(src)
        snap=loads(src['check-c2.json'])
        snap['events'][index][key]=value
        bad['check-c2.json']=dumps(snap).encode()
        try:
            b.validate_spot(bad)
        except ValueError:
            continue
        raise AssertionError('Accepted incorrect '+key)
    print('Five invalid in-memory changes rejected. No input files written.')

def main():
    src=b.data()
    html=b.safe(b.HERE/'Readout.html').read_bytes()
    check(html==b.render(),'Rebuild mismatch')
    r=parse(html.decode())
    facts(r,src)
    contrast()
    reject_bad_inputs(src)
    roster=loads((b.HERE/'roster.json').read_bytes())
    check(len(roster)==len(set(x['name'] for x in roster))==15 and all(len(x)==5 and all(x.values()) for x in roster),'Roster')
    print('Standalone source, input reconciliation, CSP, internal anchors and roster verified.')
    print('Browser layout, printing and interaction not executed under offline restrictions.')
if __name__=='__main__':
    main()
