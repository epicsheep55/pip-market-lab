"""Manual comparison for a closed 5-minute window. Never scheduled."""
from pathlib import Path
import datetime as dt, time, runpy, sys, json, hashlib
HERE=Path(__file__).resolve().parent
base=HERE.parent
def need(x):
    if not x:raise ValueError('Unsupported receipt')
def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()
def roster():
    original=runpy.run_path(str(base.parent/'iex.py'))['SYMBOLS']
    source=(HERE.parents[3]/'world33/dataset/first/inputs/nasdaq.txt')
    need(sha(source)=='8a5f9fe98c6ec5f78ca99d127f34d9df4041474c6ab9c6704ad9129d9c315948')
    lines={r[0]:r for r in (row.split('|') for row in source.read_text().splitlines())}
    screen=json.loads((base/'AppMovers.json').read_bytes())
    need(screen['asof_utc']=='2026-12-30T17:34:00.124086438Z')
    selected={}
    for side in ('gainers','losers'):
        chosen=[]
        for x in screen[side]:
            sym=x['symbol']
            if sym in ('FLYX.WS','CLBR.WS','NE.WS'):continue
            r=lines[sym]
            need(r[3]=='N' and r[6:]==['N','N'])
            kind=r[1].split(' - ')[-1].lower()
            if any(q in kind for q in ('warrant','right','unit')):continue
            need(kind.endswith(('common stock','ordinary shares','american depositary shares')))
            chosen.append(dict(x,name=r[1],status=r[4]))
            if len(chosen)==5:break
        need(len(chosen)==5)
        selected[side]=chosen
    symbols=sorted(list(original)+[v['symbol'] for rows in selected.values() for v in rows])
    need(len(set(symbols))==len(symbols)==31)
    return symbols,selected
def slot():
    return '2026-12-30T17:40:00'<=dt.datetime.now(dt.UTC).isoformat()<'2026-12-30T17:45:00'
def observe():
    symbols,selected=roster()
    source=base/'reader.py'
    need(sha(source)=='f10f79abe6dd4d560cb62df0e69b803f7cd4df406f3c5eaf7ebd0f006a9b5f03')
    m=runpy.run_path(str(source))
    tag=runpy.run_path(str(base.parent/'iex.py'))['stamp']
    output=dict(research_only=True,orders=0,source='Alpaca Trading Paper',symbols=symbols,
                plan=sha(HERE/'Plan.md'),program=sha(Path(__file__)),feed='iex',currency='USD',movers=selected,started=tag(time.time_ns()))
    exe=m['check_config']()
    with m['connect'](exe) as call:
        tid,t=m['start'](call)
        def get(k,args):return m['read'](call,tid,t,k,args)
        c=get('get_clock',{})
        seen=time.time_ns()
        need(c['is_open']is True and abs(dt.datetime.fromisoformat(c['timestamp']).timestamp()-seen/1e9)<=30)
        since=dt.datetime.fromtimestamp(seen//10**9-86400,dt.UTC).strftime('%Y-%m-%dT%H:%M:%SZ')
        output.update(clock=dt.datetime.fromisoformat(c['timestamp']).astimezone(dt.UTC).isoformat(),checked=tag(seen),is_open=True,since=since)
        n=get('get_news',{'symbols':','.join(symbols),'start':since,'limit':50,'sort':'desc','include_content':False})
        output.update(news_seen=tag(time.time_ns()),news_page=m['news_fields'](n))
        output.update(quote_requested=tag(time.time_ns()))
        q=get('get_stock_latest_quote',{'symbols':','.join(symbols),'feed':'iex','currency':'USD'})
        output.update(quote_seen=tag(time.time_ns()),quote_page=m['quote_fields'](q,symbols),inside=slot())
    return output
if __name__=='__main__':
    need(sys.argv[1:]==['observe'] and slot())
    with (HERE/'Started.txt').open('x',encoding='ascii') as marker:marker.write(dt.datetime.now(dt.UTC).isoformat())
    try:o=observe()
    except Exception as e:o={'research_only':True,'orders':0,'unavailable':type(e).__name__}
    with (HERE/'Observed.json').open('x',encoding='ascii',newline='\n') as f:json.dump(o,f,allow_nan=False,indent=2,sort_keys=True);f.write('\n')
    print(o.get('quote_seen'),o.get('inside'),o.get('unavailable'),sha(HERE/'Observed.json'))
