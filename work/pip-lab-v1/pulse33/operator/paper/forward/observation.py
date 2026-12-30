"""One manual market-only observation inside a named UTC slot, never scheduled."""
from pathlib import Path
import os,runpy,sys,time
HERE=Path(__file__).resolve().parent
R=runpy.run_path(str(HERE/'rules.py'))
need,inside,stamp,digest,encode,load,M=(R[x]for x in ['need','inside','stamp','digest','encode','load','M'])
def now(k):
    t=time.time_ns()
    need(inside(k,t),'Observation expired')
    return stamp(t)

def collect(k,start,version):
    budget=M['guard']['check']()
    need(budget['below_venue_minimum_before_costs']and not budget['execution_allowed'],'Review the stock terms')
    symbols=M['symbols']
    packet={'slot':k,'research_only':True,'orders':0,'started':start,'protocol':version,'sizing':budget,
            'feed':'iex','currency':'USD','symbols':symbols}
    exe=M['check_config']()
    with M['connect'](exe)as call:
        tid=call('thread/start',{'ephemeral':True,'sandbox':'read-only','cwd':os.getcwd()})['thread']['id']
        tools=M['inventory'](call,tid)
        def read(method,args):
            now(k)
            return M['read'](call,tid,tools,method,args)
        c=read('get_clock',{})
        chk=time.time_ns()
        clk=M['market_time'](c['timestamp'])
        need(c.get('is_open')is True and abs(clk-chk)<=30*R['SEC'],'Clock unavailable')
        packet.update(checked=stamp(chk),provider=stamp(clk),open=True)
        if k in R['SINCE']:
            cutoff=R['SINCE'][k]
            n=read('get_news',dict(symbols=','.join(symbols),start=cutoff,limit=50,sort='desc',include_content=False))
            ns=now(k)
            need(n.get('next_page_token')is None or type(n.get('next_page_token'))is str,'Paging type')
            packet.update(news_start=cutoff,news_seen=ns,news_page=M['base']['news_fields'](n))
        packet['requested']=now(k)
        q=read('get_stock_latest_quote',dict(symbols=','.join(symbols),feed='iex',currency='USD'))
        packet['seen']=now(k)
        packet['quote_page']=M['base']['quote_fields'](q,symbols)
    packet.update(R['derive'](packet))
    R['confirm'](packet,k)
    return packet

def fresh(path,blob):
    with path.open('xb')as f:f.write(blob)
def run(k):
    start=now(k)
    version=digest(HERE/'Frozen.json')
    spec=load(HERE/'Frozen.json')
    need(R['clock'](spec['fixed'])<R['clock'](R['SINCE']['a1'])and
         all(digest(HERE/name)==value for name,value in spec['files'].items()),'Protocol changed')
    target=HERE/(k+'.json')
    need(not target.exists()and not (HERE/'Refusal.txt').exists(),'Already attempted or suspended')
    fresh(HERE/(k+'.started'),(start+'\n').encode('ascii'))
    try:out=collect(k,start,version)
    except Exception as err:
        out=dict(slot=k,started=start,protocol=version,research_only=True,orders=0,unavailable=type(err).__name__)
        fresh(HERE/'Refusal.txt',(k+' '+out['unavailable']+'\n').encode('ascii'))
    fresh(target,encode(out))
    print(k,digest(target),out.get('seen','no data'),out.get('screen',{}).get('research_prices'),
          out.get('selection',{}).get('reason',''),out.get('unavailable',''))
    return int('unavailable'in out)

if __name__=='__main__':
    if len(sys.argv)!=2 or sys.argv[1]not in R['SLOTS'] or not (__debug__ and sys.flags.isolated and sys.flags.no_site
                and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
        raise SystemExit('Select one manual slot with isolated Python 3.12.')
    raise SystemExit(run(sys.argv[1]))
