"""Compact offline experimental reader. All money measures exported as quote cents."""
from verify import *
from csv import writer
from io import StringIO,BytesIO
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import tempfile,base64
OUT=A.parents[3]/'outputs/Pip-Leap/Experiments'
STAGE=A/'stage2'
WEB=A.parents[2]/'pip-marks/dashboard/web'
def encode(x):
    return (json.dumps(x,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def fixed(path):
    ok(path.is_file()and path.resolve()==path)
    return path.read_bytes()
def rows(lst):
    io=StringIO(newline='')
    w=writer(io); w.writerows(lst)
    return io.getvalue().encode()
def prices(v):return round(float(Fraction(v)/10**9),9)
def stamp(block,hour=0):
    return (datetime(2025,2,1)+timedelta(days=block*30,hours=hour)).strftime('%Y-%m-%d %H:00')
def model(r,mode):
    if r['ix']is None:
        return {'gain':0,'action':'Cash'}
    values=r['values']['primary'if mode=='par'else mode][r['ix']]
    gain=values[0]+(9327265425 if mode=='par'else 0)
    return dict(gain=prices(gain),action='Stop'if values[2]else 'End',sold=stamp(r['b'],values[1]),
                hours=values[1]-r['ix']*24-2)
def make(trials,stats):
    out={}
    csv1=[['group','coin','period_utc','model','trigger_hour_utc','entry_hour_utc','entry_ratio','exit_hour_utc','result','pnl_us_cents']]
    for name,r in trials['panels'].items():
        g=out[name]=dict(slots=[],costs={})
        for row in sorted(r['samples'],key=lambda r:(r['asset'],r['b'])):
            block=row['b']
            cell=dict(asset=row['asset'],b=block,start=stamp(block)[:10],end=stamp(block,719)[:10])

            h=row['hit']
            if h:
                cell.update(trigger=stamp(block,h['day']*24+1),entry=stamp(block,h['day']*24+2),
                            ratio=h['buy']/h['initial'],holds=h['holds'])
            for mode in ('primary','par','raw','stress','forward'):
                val=cell[mode]=model(row,mode)
                csv1.append([name,cell['asset'],cell['start'],mode,cell.get('trigger',''),cell.get('entry',''),
                    cell.get('ratio',''),val.get('sold',''),val['action'],val['gain']])
            g['slots'].append(cell)
        for mode in ('primary','par','raw','stress','forward'):
            tab=r['test'][mode]
            avg={k:prices(v)for k,v in tab['full']['means'].items()}
            g['costs'][mode]=dict(avg=avg,stats=tab['full']['stats'],
                early=prices(tab['early']['means']['candidate']),late=prices(tab['late']['means']['candidate']))
            for span,idx in [('full',None),('early',0),('late',1)]:
                sub=[c[mode]for c in g['slots']if idx is None or c['b']//9==idx]
                ok(abs(sum(v['gain']for v in sub)/len(sub)-prices(tab[span]['means']['candidate']))<1e-8)
                ok(sum(v['action']=='Stop'for v in sub)==tab[span]['stats']['stop'])
                ok(sum(v['gain']>0 for v in sub)==tab[span]['stats']['positive'])
    names=['attempts','vacancies','received','current','hint','eligible','supported','strict','strict_mints','venue_sum','all_identities']
    csv2=[['scenario','part','arm']+names]
    def trim(x):
        cell={}
        for arm in ['base','preview']:
            cell[arm]={n:x[arm].get(n,0)for n in names}
            csv2.append([x.get('world','total'),x['half']+1 if 'half'in x else 'full',arm,*cell[arm].values()])
        return cell

    out.update(overall=trim(stats['overall']),worlds=[trim(x)for x in stats['worlds']])
    for x in stats['halves']:trim(x)
    s=out['overall']
    ok((s['base']['strict'],s['preview']['strict'])==(1712,1779))
    check=stats['overall']['paired']
    ok([check[k]for k in ('strict_common_gain','strict_common_loss','strict_in','strict_out','extra_attempts','fewer_attempts')]==[4,7,293,223,5,2])
    ok(len(csv1)==1081 and len(csv2)==147)
    return {'Examples.csv':rows(csv1),'Scans.csv':rows(csv2),'Examples.json':encode(out)}
def sha(b):return hashlib.sha256(b).hexdigest()
def sums(payload):return ''.join(f'{sha(b)}  {f}\n'for f,b in sorted(payload.items())).encode()
def bundle(files):
    archive=BytesIO()
    with ZipFile(archive,'w',compression=ZIP_DEFLATED)as z:
        for fname,content in sorted(files.items()):
            info=ZipInfo(fname,date_time=(2026,12,26,23,0,0));info.compress_type=ZIP_DEFLATED
            z.writestr(info,content)
    return archive.getvalue()
def assets():
    parts=make(*compare())
    html=fixed(A/'experiment.html').decode()
    theme=fixed(A.parent/'weekly/reader.css')+b'\n'+fixed(A/'experiment.css')
    for token,value in [('__STYLE__',theme.decode()),('__FONT__',base64.b64encode(fixed(WEB/'manrope.woff2')).decode()),
            ('__DATA__',parts['Examples.json'].decode().replace('<','\\u003c')),('__SCRIPT__',fixed(A/'experiment.js').decode())]:
        ok(html.count(token)==1,token)
        html=html.replace(token,value)
    ok(all(forbid not in html for forbid in ('https:','http:','fetch(','XMLHttpRequest')))
    parts['Experiments.html']=html.encode()
    kit={}

    names={
        A:'cross_check.py verify.py result.json evaluate.py test_anchor.py reconciliation.json',
        B:'Cost-anchor.md cost-source.json cost-results.json cost-mixed.json cost-ecosystem.json cost_math.py cost_anchor.py cost_grid.py cost_scores.py cost_tests.py cost_attribution.py cost-attribution.json sequence-independent.json',
        P:'sequence-results.json sequence2-lock.json ledger-lock.json tape-lock.json sequence-lock.json worlds.ndjson.gz matched.ndjson.gz tape.py seq_metrics2.py Definitions.md Sequences.md Vacancies.md',
        V:'check_pair_ledger.py check_sequences.py'}
    for folder,entries in names.items():
        for f in entries.split():kit[(folder/f).relative_to(ROOT).as_posix()]=fixed(folder/f)
    kit['README.txt']=b"""Offline check for Pip experiments | Python 3.11 or newer

Extract the complete archive into one folder. In that folder run

python -B architecture/anchor/verify.py

The verifier compares two separately coded historical ledgers and recomputes matched controls from exact outcomes. It also checks simulated inspections against the input tape and reconciles their counts with two calculators. No credentials, external data, user balances or transactions are needed.

director/Cost-anchor.md gives the historical design. The price inputs were Binance public spot USDT candles from https://data.binance.vision/ . Historical archives and trading software are excluded. The included original historical evaluators document how the supplied ledgers were built, and require the separate source archives for new runs.

architecture/priority/Sequences.md, Vacancies.md and Definitions.md document the scanner test, including a failed fixed-work expectation. The supplied audit replays the outcomes of selection on the recorded choices. It does not run the scanner or reselect markets. The synthetic market outcomes cannot measure profit or be treated as review approvals.

Every example starts anew. Amounts inside the historical ledgers use 100,000 units per micro-dollar of assumed quote value. Figures in Examples.csv are US cents. The archive includes the displayed reader, both tables and their checksums.
"""
    parts['Manrope-license.txt']=fixed(WEB/'manrope-LICENSE.txt')
    kit.update(parts)
    kit['SHA256SUMS.txt']=sums(kit)
    parts['Evidence.zip']=bundle(kit)
    parts['SHA256SUMS.txt']=sums(parts)
    return parts

def validate(p,parts,extract):
    ok(p.resolve()==p and p.is_dir())
    ok({f.name for f in p.iterdir()}==set(parts))
    for f,b in parts.items():ok(fixed(p/f)==b,'content '+f)
    if extract:
        with tempfile.TemporaryDirectory()as tmp:
            root=Path(tmp)
            with ZipFile(p/'Evidence.zip')as z:
                ok(z.testzip()is None and len(z.namelist())==len(set(z.namelist())))
                names=set(z.namelist())
                for n in names:
                    q=root/n
                    ok(q.resolve().is_relative_to(root.resolve())and not Path(n).is_absolute() and '..' not in Path(n).parts)
                    q.parent.mkdir(parents=True,exist_ok=True)
                    with q.open('xb')as w:w.write(z.read(n))
                ok(fixed(root/'SHA256SUMS.txt')==sums({n:fixed(root/n)for n in names if n!='SHA256SUMS.txt'}))
                status=subprocess.check_output([sys.executable,'-B','-X','utf8','architecture/anchor/verify.py'],cwd=root,timeout=92)
                ok(b'All checks passed'in status)
def publish(kind):
    parts=assets()
    ok(kind in ['preview','publish','verify'])
    out=STAGE if kind=='preview'else OUT
    if kind=='publish':validate(STAGE,parts,False)
    if kind!='verify':
        ok(out.resolve()==out)
        out.mkdir(exist_ok=True,parents=True)
        for file,b in parts.items():
            path=out/file
            if path.exists():
                ok(fixed(path)==b,'changed '+file)
            else:
                with path.open('xb')as handle:handle.write(b)
    validate(out,parts,kind!='publish')
    print(kind,sha(parts['Experiments.html']),sha(parts['Evidence.zip']),len(parts['Evidence.zip']))
if __name__=='__main__':publish(sys.argv[1])
