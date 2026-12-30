"""Build a local comparison from prespecified, checked ledgers."""
from pathlib import Path
from hashlib import sha256
import csv, json,sys,base64,html, re,datetime
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
ROOT=LAB.parents[1]
PUB=ROOT/'outputs'/'Pip-Strategies'
sys.path.insert(0,str(LAB/'results_room'))
from values import fresh,h,check,source,get
from build import FONTS,b64
MODES=['Keep','Replace','Reset','Hold','BTC']
def csvinput(p):
    return list(csv.DictReader(p.read_text(encoding='utf8').splitlines()))
def checked():
    r=LAB/'three_places'
    matched=json.loads(source(r/'Match.json','8ee00e6bcd1bd84067d2873ebe619ae2eb505dec2b36b69c99238fc9e95fae1f'))
    for f,sha in matched['operator'].items():source(r/f,sha)
    check(matched['matched'])
    sub=LAB/'teams'/'creative_resize'
    check(h((sub/'Accounts.csv').read_bytes())==json.loads((sub/'Results.json').read_bytes())['sealed']['files']['Accounts']['sha256'])
    a=json.loads((r/'Accounts.json').read_bytes())
    d=csvinput(r/'Daily.csv')
    no=csvinput(r/'Declined.csv')
    t=csvinput(r/'Sales.csv')
    size=csvinput(sub/'Accounts.csv')
    res={}
    for window,days in [('early',1461),('later',1065)]:
        res[window]={}
        for cost in ('standard','stress'):
            view=res[window][cost]={}
            def subset(b):
                return [x for x in b if x['window']==window and x['cost']==cost and not x['excluded']]
            main=subset(a)
            cal=subset(d);deny=subset(no);sold=subset(t)
            view['amount']=[{k:int(x[k])for k in ['final','sales','below62','rejected']}|{'mode':x['mode'],'drawdown':float(x['drawdown_pct'])}for x in subset(size)if int(x['haircut'])==0]
            check([x['mode']for x in view['amount']]==['Fixed62','Fixed42','Flexible'])
            for m in MODES:
                def section(b):return [x for x in b if x['mode']==m]
                info,=section(main)
                marks=section(cal)
                data={k:info[k]for k in ('final','gross','net','fees','sales','wins','drawdown_pct','rejected','without_year','without_best','stops')}
                y=[int(x['equity'])for x in marks]
                check(len(y)==days and y[-1]==data['final'] and data['final']==8000000+data['net'])
                dates=[x['date']for x in marks];first=datetime.date.fromisoformat(dates[0])
                check(all(str(first+datetime.timedelta(days=i))==x for i,x in enumerate(dates)))
                best=info['best']
                misses=section(deny)
                check(len(misses)==data['rejected'])
                data.update(ys=y,first=dates[0],top=best['net'],topName=best['ticker'],bestExit=best['exit'],
                    held=len(set(x['entry']for x in section(sold))),blocks=len(set(x['date']for x in misses)),
                    firstBlocked=misses[0]['date']if misses else None)
                check(data['net']==sum(int(x['net'])for x in section(sold))and data['net']==data['gross']-data['fees'])
                view[m]=data
            check(view['amount'][0]['final']==view['Keep']['final'])
    return res
def template():
    z=checked()
    def text(f):return (HERE/f).read_text(encoding='utf8')
    code=(text('switch.js')+'\n'+text('chart.js')).replace('@@DATA@@',json.dumps(z,separators=(',',':'),allow_nan=False))
    assert '</script'not in code
    raw=text('index.src')
    for part,target in re.findall('href="@@([BL])@@([^"#]+)',raw):
        q=(PUB if part=='B'else LAB)/target
        check(q.resolve()==q and q.is_file())
    replacements={'CSS':text('theme.css'),'JS':code,'HASH':b64(sha256(code.encode()).digest()),'FONT':b64(get(FONTS+'manrope.woff2')),
                  'LIC':html.escape(get(FONTS+'manrope-LICENSE.txt').decode()),'B':PUB.as_uri()+'/','L':LAB.as_uri()+'/'}
    for k,v in replacements.items():raw=raw.replace('@@'+k+'@@',v)
    check('@@'not in raw and 'fetch('not in raw and raw.count('<script>')==1)
    return raw.encode()
if __name__=='__main__':
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    out=template()
    name='Panel-'+h(out)[:12]+'.html'
    if len(sys.argv)==1:fresh(HERE/name,out)
    else:
        check(len(sys.argv)==3 and sys.argv[1]in ['publish','check']and h(out)==sys.argv[2])
        check((HERE/name).read_bytes()==out)
        live=PUB/'Creative.html'
        if sys.argv[1]=='publish':fresh(live,out)
        check(live.resolve()==live and live.read_bytes()==out)
    print(name,h(out),len(out))
