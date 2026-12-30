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
NAME='Progress.html'
SCRIPT=('main.js','evidence.js')
STYLES=('style.css','scale.css')

def extra(tags,full):
    p=tags['OUT']
    d=tags['LAB']
    summary='<article><h3>Four apparent doublings</h3><p>Looking back at 660 possible starts in one day, four had a price that could double the 62¢ stake if the token accounts already existed. Another 186 were unresolved. Neither ranking picked any of those four. All four would have failed the immediate resale test.</p><p><a href="'+d+'teams/early_pressure/appendix/README.md">Inspect the four cases ↗</a></p></article>'
    summary+='<article><h3>The $1 to $40,937 claim</h3><p>The author reported 105 flips in 72 hours. There was no complete, verifiable record of funding, trades, fees and cash received. The two-bot comparison started with $10 per bot and describes a different test.</p><p><a href="'+d+'teams/viral_claim/README.md">Check the original sources ↗</a></p></article>'
    linklist=[(p+'Income.html','Income goals','Compare an income target with the capital and return it would require.'),
              (p+'Creative.html','Strategy experiments','Compare alternatives to the current voting process.'),
              (p+'Start.html#bees','What the bees earned','Compare the high point and the final result.'),
              (d+'teams/growing_book/Growth.html','Monthly selection','See the choices behind four simulated $8 accounts.'),
              (d+'teams/later_growth/README.md','Four later months','The separate $8 account earned 1.27¢ in 21 completed sales.'),
              (p+'Dashboard.html','Sample dashboard','Explore an example wallet. No live connection.'),
              (d+'teams/picker_control/README.md','Did switching help?','Compare holding, changing strategy and waiting in cash.'),
              (d+'teams/progress_review/Scale.md','Check the $40,000 math','Read the separate review of each test and fee assumption.'),
              (p+'../Pip-Checks/Start.html','Past decisions','Review recorded checks with missing prices shown separately.')]
    if full:
        linklist=[(p+'Reinvest.html','Keep the profits','How rising or falling balances affect the next trade.'),
                  (p+'Decisions.html','Entry and exit choices','Compare timed sales, entry costs and missing prices.'),
                  (p+'../Pip-Day/Guide.html','The public study','Follow one day of saved public observations.'),
                  (p+'../Pip-Day/Start.html','Review the day','See how many actual checks were counted.'),
                  (p+'../Pip-Day/TradeChecks.html','Why a buy stopped','Understand a blocked review before assuming a sale.'),
                  (p+'../Pip-Day/Approvals.html','After an approval','Compare later prices with proceeds for the same quantity.')]+linklist
    return dict(SHORT=summary,LINKS=''.join('<a href="'+l+'"><strong>'+n+'</strong><span>'+s+'</span></a>'for l,n,s in linklist),
        MOVING='<a href="'+p+'Reinvest.html">With reinvestment ↗</a>' if full else '')
if __name__=='__main__':main()
