"""Lock the buy schedule from model and level tables, without outcomes or market requests."""
import time, datetime as dt, sys, json, hashlib, math
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from sources import check_sources, digest, fresh, check
SIGNATURE='b551b641b40649235e7d291a730545e7e2816892a48aa8eb00069b6f33fee3f6'
DLL='6914897aae46f23f1840ba5e42416ffb2f5458890299a0da7bf88d5ad20801d8'
READER=HERE.parents[2]/'tmp/jev-public-reader-145'
ROOT=HERE/'public'
COLS='price_15m, price_4h, taker_flow_30m, open_interest_1h, top_trader_accounts, range_24h'
CUTS=tuple(int(dt.datetime.fromisoformat(day+'T00:00:00+00:00').timestamp())for day in ('2024-01-01','2025-04-01','2026-07-01'))
SYMS=('BNB','BTC','DOGE','ETH','LTC','XRP')

def checked():
    check(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site)
    check(READER.resolve()==READER and (READER/'_duckdb.pyd').resolve()==READER/'_duckdb.pyd')
    check(digest((READER/'_duckdb.pyd').read_bytes())==DLL)
    check(SIGNATURE==check_sources())
    sys.path.insert(0,str(READER))
    import _duckdb
    check(_duckdb.__version__=='2.0.1')
    db=_duckdb.connect(':memory:',config={'autoinstall_known_extensions':'false','autoload_known_extensions':'false',
        'threads':'1','memory_limit':'320MB','preserve_insertion_order':'true','allow_unsigned_extensions':'false'})
    return db

def save(name,x):
    b=(json.dumps(x,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
    fresh(HERE/name,b)
    return digest(b)

def load_numeric(d):
    for table,file in [('states','levels'),('answers','table')]:
        d.execute('CREATE TEMP TABLE '+table+' AS SELECT * FROM read_parquet(?)',[str(ROOT/('intraday_'+file+'.parquet'))])
        q=' AND '.join(col+' BETWEEN 0 AND 4' for col in COLS.split(', '))
        check(d.execute('SELECT count(*)=count(*) FILTER(WHERE '+q+') FROM '+table).fetchone()[0])
    rows,states,valid,within=d.execute('SELECT count(*),count(DISTINCT ('+COLS+''')),count(p_buy-p_sell),
    count(*) FILTER(WHERE p_buy BETWEEN 0 AND 1 AND p_sell BETWEEN 0 AND 1 AND p_wait BETWEEN 0 AND 1)
    FROM answers''').fetchone()
    check(rows==states==valid==within==15625)
    check(tuple(y[0] for y in d.execute('SELECT DISTINCT symbol FROM states ORDER BY 1').fetchall())==SYMS)
    check(d.execute('SELECT count(*)=count(DISTINCT (symbol,ts)) AND count(*)=count(ts) AND count(*)=count(symbol) FROM states').fetchone()[0])
    d.execute('CREATE TEMP TABLE signals AS SELECT ts,epoch_ns(ts)//1000000000 as stamp,symbol,p_buy-p_sell AS z FROM states JOIN answers USING ('+COLS+')')
    check(d.execute('SELECT count(*)=(SELECT count(*) FROM states) AND count(*)=count(z) FROM signals').fetchone()[0])
    n,instants,outside,touch,decimal_diff=d.execute('''SELECT count(*),count(distinct ts),
        count(*) FILTER(WHERE stamp < ? OR stamp>= ? OR epoch_ns(ts)%900000000000<>0),
        count(*) FILTER(WHERE abs(abs(z)-.25)<1e-12),
        count(*) FILTER(WHERE (abs(z)>=.25)<>(round(abs(z),12)>=.25))
        FROM signals''',[CUTS[0],CUTS[2]]).fetchone()
    check(outside==0)
    sums=d.execute('''SELECT count(*) FILTER(WHERE abs(p_buy+p_sell+p_wait-1)>1e-12),min(p_buy+p_sell+p_wait),max(p_buy+p_sell+p_wait)
                      FROM answers''').fetchone()
    return dict(states=n,instants=instants,possible_stamps=(CUTS[2]-CUTS[0])//900,unique_templates=rows,
             decision_scores_near_boundary=touch,source_trigger_differences_if_rounded=decimal_diff,sum_checks=sums)

def decide(d):
    stats=load_numeric(d)
    # All inputs and the entire 6-name comparison group must be available before choosing.
    d.execute('''CREATE TEMP TABLE choice AS
       SELECT stamp,stamp//86400 AS day,symbol,z,
           count(*) OVER (PARTITION BY stamp) AS candidates,
           max(z) OVER (PARTITION BY stamp) AS strongest
       FROM signals''')
    answer=[]
    for label,a,b in zip(('early','late'),CUTS,CUTS[1:]):
        n=(b-a)//86400
        complete,avail=d.execute('''SELECT count(DISTINCT stamp), count(DISTINCT day)
            FROM choice WHERE candidates=6 AND stamp>=? AND stamp<=?''',[a,b-1200]).fetchone()
        rows=d.execute('''SELECT stamp,symbol,z,exact_ties,almost_ties
            FROM (SELECT stamp,day,symbol,z,
                count(*) FILTER(WHERE strongest=z) OVER (PARTITION BY stamp) AS exact_ties,
                count(*) FILTER(WHERE strongest<>z AND strongest-z<1e-12) OVER (PARTITION BY stamp) AS almost_ties
                FROM choice WHERE candidates=6 AND stamp>=? AND stamp<=? AND z>=.25)
            QUALIFY row_number() OVER (PARTITION BY day ORDER BY stamp ASC,z DESC,symbol ASC)=1
            ORDER BY day''',[a,b-1200]).fetchall()
        check(len(rows)==len({z[0]//86400 for z in rows})<=avail<=n)
        picks=[dict(t=t,s=s,z=z,ties=ties,close=close) for t,s,z,ties,close in rows]
        answer.append(dict(half=label,calendar_days=n,complete_stamps=complete,missing_days=n-avail,
                no_buy=avail-len(picks),picked=len(picks),exact_ties=sum(x['ties']>1 for x in picks),
                near_ties=sum(x['close']>0 for x in picks),schedule=picks))
    return dict(sources=SIGNATURE,reader=DLL,method=digest(Path(__file__).read_bytes()),stats=stats,periods=answer)

if __name__=='__main__':
    with checked() as d:
        result=decide(d)
    print(save('Calendar.json',result),result['stats'])
    for x in result['periods']:print({k:v for k,v in x.items() if k!='schedule'})
