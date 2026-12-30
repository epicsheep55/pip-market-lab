from packet import *
from routes import routes
import os,base64,tempfile
WEB=LAB.parent/'pip-marks/dashboard/web'
def csvs(data):
    heads='id rule first_month until_exclusive state closed_sales net_u standard_cash_u higher_cost_net_u lower_cost_net_u closed_only_u fees_u best_sale_removed_u largest_settled_drop_u hold_reference reference_net_u repeated_intervals study_screen_met'.split()
    out=[heads]
    trades=['id decision_utc symbol entry_utc exit_utc reason principal_u net_u settled_cash_u'.split()]
    gaps=['id symbol entry_utc first_missing_utc'.split()]
    for v in data['rows']:
        out.append([v['key'],v['caption'],*v['period'],v['mark'],v['sales'],v['primary'],None if v['primary'] is None else v['primary']+START,v['stress'],v['lower'],v['closed'],v['cost'],v['omit'],v['draw'],'BTC'if v['observation']==3 else 'SOL',v['reference'],v['repeated'],v['passed_protocol']])
        for t in v['ledger']:
            trades.append([v['key'],utc(t[0]),t[1],utc(t[2]),utc(t[3]),*t[4:]])
        if v['gap']:
            g=v['gap'];gaps.append([v['key'],g.get('asset',g.get('symbol')),utc(g['entry']),utc(g['unknown'])])
    floor=data['floors']
    ec=[['case',*floor['event_columns']]]
    for case,events in zip(floor['cases'],floor['events'],strict=True):
        ec.extend([case[0],*x] for x in events)
    items={}
    for name,n,table in (('Results',54,out),('Sales',3128,trades),('Gaps',19,gaps),('Core-cases',768,[floor['case_columns'],*floor['cases']]),('Core-events',3840,ec)):
        ok(len(table)==n+1 and len(set(map(len,table)))==1,name)
        items[name+'.csv']=csv_bytes(table)
    return items
def html(data):
    body=get(HERE/'Home.html')
    style=get(HERE/'base.css')+b'\n'+get(HERE/'small.css')
    font=get(WEB/'manrope.woff2','8c2def024c1bf31aacf3624ae3c4d701269b4ec3dc765c04830839f0d36b2d9e')
    style=style.replace(b'@FONT@',base64.b64encode(font))
    js=b'\n'.join(get(HERE/x)for x in ('results.js','core.js','nav.js'))
    data=dump(data).replace(b'<',b'\\u003c').replace(b'>',b'\\u003e').replace(b'&',b'\\u0026')
    for token,raw in ((b'@DATA@',data),(b'@STYLE@',style),(b'@CODE@',js)):
        ok(body.count(token)==1)
        body=body.replace(token,raw)
    ok(body.count(b'<script')==body.count(b'</script>')==2)
    return body
def build():
    p=packet()
    files=csvs(p)
    p['routes']=routes()
    files.update({'Start.html':html(p),'Readme.md':get(HERE/'Readme.md'),'manrope-LICENSE.txt':get(WEB/'manrope-LICENSE.txt')})
    for group,items in p['routes']:
        for href,*_ in items:
            if '/'not in href:ok(href in files,href)
    files['SHA256SUMS']=''.join(f'{sha(data)}  {key}\n'for key,data in sorted(files.items())).encode()
    return files
def check(folder,files):
    ok(folder.is_dir() and folder==folder.resolve() and not folder.is_symlink() and {p.name for p in folder.iterdir()}==set(files),'folder inventory')
    for name,b in files.items():ok(get(folder/name)==b,'changed '+name)
def save(folder,files):
    ok(folder==folder.resolve()and not folder.is_symlink()and folder.parent.is_dir())
    if not folder.exists():
        draft=Path(tempfile.mkdtemp(prefix='.wb-',dir=folder.parent))
        for name,b in files.items():
            ok((draft/name).parent==draft)
            with (draft/name).open('xb')as f:f.write(b)
        check(draft,files)
        ok(not folder.exists())
        draft.rename(folder)
    check(folder,files)
def main():
    cmd,*args=sys.argv[1:]
    ok(cmd in ('stage','publish','verify'))
    files=build();h=sha(files['SHA256SUMS'])
    d=HERE/('review-'+h[:10])
    if cmd=='stage':
        ok(not args)
        save(d,files)
    else:
        ok(args==[h])
        check(d,files)
        if cmd=='publish':save(OUT,files)
        else:check(OUT,files)
    print(cmd,h,len(files['Start.html']),len(files))
if __name__=='__main__':main()
