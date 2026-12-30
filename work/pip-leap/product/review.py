"""Independent static readout review. Does not run the page, JS or external programs."""
from html.parser import HTMLParser
from itertools import combinations
from json import loads
import re
import build as b
from verify import check

class Static(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack=[]
        self.focus=[]
        self.words=[]
        self.hidden=[]
        self.headings=[]
    def handle_starttag(self,name,attrs):
        a=dict(attrs)
        check('tabindex' not in a or a['tabindex']=='0','Tab order override')
        if name in ('meta','br'):
            return
        hidden=bool(self.stack and self.stack[-1][1]) or 'hidden' in a or a.get('aria-hidden')=='true' or name in ('style','script','head')
        self.stack.append((name,hidden))
        if name in ('a','button') or 'tabindex' in a:
            check('disabled' not in a,'Disabled focus stop')
            if name=='div':
                check(a.get('role')=='region' and a.get('aria-label'),'Region label')
            (self.hidden if hidden else self.focus).append((name,a))
        if name in ('h1','h2','h3') and not hidden:
            self.headings.append(int(name[1]))
    def handle_data(self,s):
        if self.stack and not self.stack[-1][1]:
            self.words.append(s)
    def handle_endtag(self,name):
        check(self.stack.pop()[0]==name,'Unexpected closing tag')

def run():
    doc=b.safe(b.HERE/'Readout.html').read_text(encoding='utf-8')
    page=Static()
    page.feed(doc)
    content=' '.join(' '.join(page.words).split())
    required=('Every saved Binance flag had a minimum order higher than the $0.82 cap.',
              '5 USDT','20 had a later price','Both were TAO.','Some repeat or share the same market move.',
              '0.20% allowance','2 of 20','−0.116%','−0.290%','3 awaiting a later price',
              'No allowance','0.50% allowance','11 yes votes fail if liquidity fails',
              '−0.021 percentage points','zero confirmed purchases','−$0.35580',
              '$0.723662','$0.09327265425','$0.81999915425','$0.6974635',
              '0.066%','0.067%','Repeated assets and overlapping times')
    for phrase in required:
        check(phrase in content,'Missing static text '+phrase)
    check(page.focus[0][1]['href']=='#main' and page.focus[-1][1]['href']=='#top','Skip and return order')
    check([n for n,_ in page.hidden]==['button']*3,'Optional controls')
    check(sum(n=='div' for n,_ in page.focus)==2,'Both table regions')
    check(len(page.focus)==10,'Static tab stops')
    check(page.headings[0]==1 and all(y-x<=1 for x,y in zip(page.headings,page.headings[1:])),'Heading hierarchy')
    css=doc.split('<style>')[1].split('</style>')[0]
    js=doc.split('<script>')[1].split('</script>')[0]
    check(':focus-visible{outline:3px solid' in css and '.skip:focus{transform:none}' in css,'Visible focus')
    check('.tablebox{max-width:100%;overflow-x:auto}' in css,'Narrow table access')
    check('.case.inactive{display:none}' in css and 'case inactive' not in doc,'No-script visibility')
    check(js.index('addEventListener("click"') < js.index('control.hidden = false') and
         'button.setAttribute("aria-pressed"' in js and 'aria-live="polite"' in doc,'Enhancement order')
    check(not re.search(r'keydown|preventDefault|autofocus|contenteditable|role="application"',doc),'Native keyboard behavior')
    print(len(required),'critical phrases in static accessible text. 10 focus stops with no JS, 3 optional native buttons.')
    rows=loads(b.data()['check-c2.json'])['events']
    windows=sorted((r['at'],r['mark']) for r in rows if r['mark'] is not None)
    def fits(pick):
        return all(a[1]<=b[0] for a,b in zip(pick,pick[1:]))
    ok4=sum(fits(group) for group in combinations(windows,4))
    ok5=sum(fits(group) for group in combinations(windows,5))
    check(ok4>0 and ok5==0,'Overlap evidence')
    check(sum(r['yes']<10 for r in rows)==0 and len(set(w[0] for w in windows))==12,'Flag data')
    print(f'Exhaustive intervals. {ok4} non-overlapping sets of four, {ok5} sets of five, across 12 distinct starts.')
    print('Only flagged observations have outcomes in this snapshot. No rejected-case control comparison is possible.')
    print('This check covers static markup and logic only, without browser or assistive technology execution.')
if __name__=='__main__':
    run()
