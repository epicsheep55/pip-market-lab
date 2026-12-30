"""Walk local research links and fragments without starting a browser or using a network."""
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit,unquote
from collections import Counter
ROOT=Path(__file__).resolve().parents[4]/'outputs'
SEED=ROOT/'Pip-Leap/Desk/Today.html'
class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs=[]
        self.ids=[]
    def handle_starttag(self,tag,attrs):
        d=dict(attrs)
        if 'id'in d:self.ids.append(d['id'])
        if tag=='a' and 'href'in d:self.hrefs.append(d['href'])
def run():
    cache={};seen=set();todo=[SEED];frags=[];links=Counter();problems=[]
    while todo:
        cur=todo.pop()
        if cur in seen:continue
        seen.add(cur)
        if not cur.is_relative_to(ROOT) or cur.resolve()!=cur or not cur.is_file():
            problems.append(('not a file',cur.name));continue
        if cur.suffix.lower() not in {'.htm','.html'}:continue
        if cur.stat().st_size>15_000_000:raise ValueError('page size')
        p=Page();p.feed(cur.read_text(encoding='utf-8-sig'));p.close()
        cache[cur]=set(p.ids)
        if len(cache[cur])!=len(p.ids):problems.append(('duplicate id',cur.name))
        for href in p.hrefs:
            cut=urlsplit(href)
            if cut.scheme or cut.netloc:
                links['external references']+=1;continue
            if cut.path:
                target=(cur.parent/unquote(cut.path)).resolve()
                if not target.is_relative_to(ROOT):
                    problems.append(('outside',cur.name));continue
                if not target.is_file():problems.append(('link',cur.name,target.name));continue
                links['file links']+=1
                todo.append(target)
            else:target=cur
            if cut.fragment:
                frags.append((cur,target,unquote(cut.fragment)))
                links['fragments']+=1
    for p,t,f in frags:
        if t in cache and f not in cache[t]:problems.append(('fragment',p.name,t.name,f[:48]))
    print('unique pages',len(cache),'other files',len(seen)-len(cache),dict(links))
    print('static checks',len(problems),'issues',problems[:16])
    if problems:raise SystemExit(1)
if __name__=='__main__':run()
