"""Create-only preview, release from checked bytes. All links stay local."""
import sys,hashlib,os,base64,html,json,re
from pathlib import Path
here=Path(__file__).resolve().parent
lab=here.parent
outputs=lab.parents[1]/'outputs'
pub=outputs/'Pip-Strategies'
font=lab/'combined_scan/rev2/scratch/dashboard/web'
sys.path.insert(0,str(here))
from values import calculate,require
def sha(b):
    return hashlib.sha256(b).hexdigest()
def b64(b):
    return base64.b64encode(b).decode('ascii')
def receipt(p):
    require(p.is_file() and not p.is_symlink() and (p.resolve().is_relative_to(lab) or p.resolve().is_relative_to(outputs)),'input')
    data=p.read_bytes()
    key=p.relative_to(lab.parents[1]).as_posix()
    require(files.setdefault(key,sha(data))==sha(data),'changed during read')
    return data
def fetch(n):return receipt(lab/n)
def source(n):return receipt(here/n).decode('utf-8').replace('\r\n','\n')
def link(d,at):
    return os.path.relpath(d,at).replace(os.sep,'/')+'/'
def write(p,b):
    require((p.parent==here or p==pub/NAME) and not p.is_symlink(),'target')
    if not p.exists():
        with p.open('xb') as f:f.write(b)
    require(p.read_bytes()==b,'use different target')
def build(at,full):
    for entry in ('make.py','values.py','Plan.md','render.cjs'):source(entry)
    src=source('screen.src')
    data=calculate(fetch)
    j="\n'use strict';\nconst records="+json.dumps(data,separators=(',',':'),ensure_ascii=True)+';\n'+'\n'.join(source(n) for n in SCRIPT)+'\n'
    require('</script' not in j.lower(),'script')
    tags=dict(JS=j,CSS='\n'.join(source(n) for n in STYLES),HASH=b64(hashlib.sha256(j.encode()).digest()),
        OUT=link(pub,at),LAB=link(lab,at),LICENSE=html.escape(receipt(font/'manrope-LICENSE.txt').decode()),FONT=b64(receipt(font/'manrope.woff2')))
    tags.update(extra(tags,full))
    require(set(re.findall('@@([A-Z]+)@@',src))==set(tags),'unmapped field')
    doc=re.sub('@@([A-Z]+)@@',lambda m:tags[m[1]],src)
    require('@@' not in doc,'tags')
    hrefs=[]
    for href in re.findall('<a [^>]*?href="([^"]+)"',doc):
        url,_,target=href.partition('#')
        require(not any(i in url for i in ('\\',':','?','%')) and not url.startswith('/'),'path')
        if not url:
            require(doc.count('id="'+target+'"')==1,href)
            continue
        dest=(at/url).resolve()
        require(dest.is_file() and (dest.is_relative_to(lab) or dest.is_relative_to(outputs)),href)
        b=receipt(dest)
        if target:require(('id="'+target+'"').encode() in b or target=='bees' and b' bees:{name:' in b,href)
        hrefs.append((str(dest),target))
    require(len(hrefs)>=5,'sources')
    return doc.encode(),hrefs

def main():
    require(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,'runtime')
    cmd=sys.argv[1]
    require(cmd in ('preview','full','release','check'),'command')
    full=cmd!='preview'
    doc,hrefs=build(here,full)
    h=sha(doc)
    out=here/('View-'+h[:12]+'.html')
    record=(json.dumps(dict(mode='full' if full else 'preview',stage=h,inputs=files),sort_keys=True,indent=2)+'\n').encode()
    table=here/('Sources-'+h[:12]+'.json')
    if cmd in ('preview','full'):
        write(out,doc)
        write(table,record)
    else:
        require(out.read_bytes()==doc and table.read_bytes()==record and sys.argv[2]==h,'unapproved bytes')
        saved,dests=build(pub,True)
        clean=lambda b:re.sub(b'href="[^"]+"',b'href="local"',b)
        require(clean(saved)==clean(doc) and dests==hrefs,'link drift')
        out=pub/NAME
        if cmd=='release':write(out,saved)
        require(out.read_bytes()==saved,'wrong release')
        doc=saved
    print(out.name,sha(doc),len(doc),len(hrefs))
files={}
NAME='Reinvest.html'
SCRIPT=('app.js','later.js','evidence.js')
STYLES=('base.css','styles.css','later.css')
def extra(tags,full):
    d=tags['LAB']
    links=[('teams/moving_size/Monthly.csv','Adaptive mix months'),('teams/moving_policy/Monthly.csv','Monthly picker months')]
    if full:
        links=[('teams/moving_size/README.md','Adaptive mix report'),('teams/moving_policy/README.md','Monthly picker report'),
               ('teams/moving_policy/Balance.html','Inspect the changing purchases'),('teams/moving_size/MonthlyUSD.csv','Adaptive mix in dollars'),
               ('teams/moving_policy/Receipt.json','Verified report files'),('teams/compound_review/Wait.md','First qualifying month'),('teams/compound_review/README.md','Independent historical review')]
    return dict(SOURCES=''.join('<a href="'+d+f+'">'+text+'</a>' for f,text in links))
if __name__=='__main__':main()
