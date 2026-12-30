"""Small reproducible offline research viewer builder. No network, external files or active accounts."""
import sys,json,hashlib,base64,html,re,os
from pathlib import Path
from urllib.parse import urlsplit,unquote
D=Path(__file__).resolve().parent
L=D.parent
R=L.parents[1]
OUT=R/'outputs/Pip-Strategies'
F=L/'combined_scan/rev2/scratch/dashboard/web'
def need(x,why):
    if not x:raise ValueError(why)
def loaded(b):
    def pairs(q):
        a=dict(q)
        need(len(a)==len(q),'duplicate')
        return a
    def fail(t):raise ValueError('nonfinite')
    return json.loads(b,object_pairs_hook=pairs,parse_constant=fail)
def save(p,b):
    need(p.resolve()==p and p.is_relative_to(R),'path')
    if not p.exists():
        with p.open('xb') as f:f.write(b)
    need(p.read_bytes()==b,'prior receipt differs')
def sha(b):return hashlib.sha256(b).hexdigest()
def enc(b):return base64.b64encode(b).decode('ascii')
def link(p,at):return os.path.relpath(p,at).replace(os.sep,'/')+'/'
def packed(d):return (json.dumps(d,ensure_ascii=False,allow_nan=False,sort_keys=True,indent=1)+'\n').encode()
class Report:
    def __init__(self,folder,name,provider):
        self.folder=folder
        need(folder.resolve()==folder and folder.is_relative_to(L) and re.fullmatch('[A-Za-z]+',name),'location')
        self.name=name
        self.get=provider
    def read(self,p,pin=None):
        if type(p)==str:p=L/p
        need(p.is_file() and p.resolve()==p and p.is_relative_to(R),'invalid input '+str(p))
        b=p.read_bytes();key=p.relative_to(R).as_posix()
        need(self.seen.setdefault(key,sha(b))==sha(b) and (pin is None or sha(b)==pin),'unexpected change '+key)
        return b
    def text(self,p):return self.read(p).decode('utf-8-sig').replace('\r\n','\n')
    def obj(self,p,pin=None):return loaded(self.read(p,pin))
    def render(self,at):
        self.seen={}
        self.read(D/'package.py')
        self.read(self.folder/'build.py')
        data=self.get(self)
        js=json.dumps(data,ensure_ascii=True,allow_nan=False,separators=(',',':')).replace('<',r'\u003c').replace('>',r'\u003e')
        code='\n"use strict";\nconst dataset='+js+';\n'+self.text(self.folder/'ui.js')+'\n'
        css=self.text(D/'base.css')+'\n'+self.text(self.folder/'ui.css')
        parts={'JS':code,'CSS':css,'HASH':enc(hashlib.sha256(code.encode()).digest()),
         'FONT':enc(self.read(F/'manrope.woff2')),'LICENSE':html.escape(self.text(F/'manrope-LICENSE.txt')),
         'LAB':link(L,at),'OUT':link(OUT,at),'ROOT':link(R,at)}
        text=re.sub(r'@@([A-Z]+)@@',lambda k:parts[k[1]],self.text(self.folder/'layout.html'))
        need('@@' not in text and '</script' not in code.casefold() and text.count('<script>')==1
            and '<script>'+code+'</script>' in text and "default-src 'none'" in text and "script-src 'sha256-"+parts['HASH']+"'" in text,'unsafe template')
        ids=re.findall(r'\bid="([^"]+)"',text.partition('<script>')[0])
        need(len(ids)==len(set(ids)),'duplicate id')
        links=[]
        for a in re.findall(r'\bhref="([^"]+)"',text):
            s=urlsplit(html.unescape(a));f=unquote(s.path)
            need(not (s.scheme or s.netloc or s.query or '\\' in f or ':' in f or f.startswith('/')),'external link '+a)
            if f:
                dest=(at/f).resolve()
                need(dest.is_file() and dest.is_relative_to(R),'unresolved '+str(dest))
                links.append(dest.relative_to(R).as_posix())
            elif s.fragment:need(unquote(s.fragment) in ids,'id '+s.fragment)
            else:raise ValueError('empty link')
        return text.encode(),dict(inputs=self.seen,links=sorted(set(links)))
    def run(self,argv):
        need(__debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12),'use Python 3.12 -B -I -S')
        need(argv==['preview'] or len(argv)==3 and argv[0] in ('release','check'),'preview or release/check with both hashes')
        both=[]
        for at,label in [(self.folder,'Draft'),(OUT,'Delivery')]:
            b,m=self.render(at)
            key=sha(b);both.append(key)
            name=label+'-'+key[:12]
            save(self.folder/(name+'.html'),b)
            save(self.folder/(name+'.json'),packed(dict(**m,content=key,target=self.name+'.html')))
            print(name,key,len(m['links']),'links')
        if len(argv)==3:
            need(argv[1:]==both,'previews changed')
            p=OUT/(self.name+'.html')
            if argv[0]=='release':save(p,b)
            need(p.read_bytes()==b,'verify')
            print(p.name,'verified')
