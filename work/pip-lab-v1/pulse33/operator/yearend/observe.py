"""Manual, one authorized paper market observation. Never calls an account or order method."""
from pathlib import Path
import os,sys,runpy,time

HERE=Path(__file__).resolve().parent
S=runpy.run_path(str(HERE/'study.py'))
M,need,inside,stamp,SEC=(S[k] for k in ('M','need','inside','stamp','SEC'))
def clock(k):
    t=time.time_ns()
    need(inside(k,t),'outside slot')
    return t

def collect(k):
    names=M['symbols'][:]
    payload=dict(slot=k,started=stamp(clock(k)),research_only=True,orders=0,symbols=names,feed='iex',currency='USD')
    exe=M['check_config']()
    clock(k)
    with M['connect'](exe) as call:
        tid=call('thread/start',{'ephemeral':True,'sandbox':'read-only','cwd':os.getcwd()})['thread']['id']
        tools=M['inventory'](call,tid)
        queued=['get_clock']+(['get_news'] if k=='opening' else [])+['get_stock_latest_quote']
        def read(method,arguments):
            need(queued and method==queued.pop(0),'unexpected method')
            clock(k)
            result=M['read'](call,tid,tools,method,arguments)
            return result,clock(k)
        c,chk=read('get_clock',{})
        provided=M['market_time'](c['timestamp'])
        need(c.get('is_open') is True and abs(chk-provided)<=30*SEC,'market clock')
        payload.update(open=True,checked=stamp(chk),provider=stamp(provided))
        if k=='opening':
            news,when=read('get_news',dict(symbols=','.join(names),start=S['NEWS'],limit=50,
                                          include_content=False,sort='desc'))
            need(news.get('next_page_token') is None or type(news['next_page_token']) is str,'page status')
            payload.update(news_page=M['base']['news_fields'](news),news_start=S['NEWS'],news_seen=stamp(when))
            del news
        req=clock(k)
        need(req-provided<=30*SEC,'expired clock')
        prices,seen=read('get_stock_latest_quote',dict(symbols=','.join(names),feed='iex',currency='USD'))
        payload.update(requested=stamp(req),seen=stamp(seen),quote_page=M['base']['quote_fields'](prices,names))
        need(not queued)
    return payload

def run(k):
    S['reserve'](k)
    stage='market data'
    try:
        sample=collect(k)
        stage='evidence'
        S['once'](S['path'](k,'.raw.json'),sample)
        S['record'](k)
        verified=S['fetch'](k)
        print('original',verified['raw_hash'],'seal',S['digest'](S['path'](k,'.seal.json')))
    except Exception as exc:
        note=dict(slot=k,reason=type(exc).__name__,stage=stage,orders=0,reading='unavailable')
        S['once'](HERE/'HOLD',note)
        print('unavailable',k,stage,note['reason'],'no retry')
        return 1
    return 0
if __name__=='__main__':
    need(__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode)
    need(len(sys.argv)==2 and sys.argv[1] in S['SLOTS'])
    raise SystemExit(run(sys.argv[1]))
