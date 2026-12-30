"""Invented one- and two-page visits. Does a tampered aggregate survive?"""
from pathlib import Path
import sys,json,copy
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import pages,receipt
from receipt import demand
from compare import blocked
sys.path.insert(0,str(HERE.parent))
import visit
def example(length=2,outcome='ok',empty=False):
    counter=[]
    base=pages.BASE//3600000*3600000
    if length==2:xs=pages.full()[0]
    else:
        obj=pages.envelope(n=1,cursor=None)
        if empty:obj['data']['data'][0]['tvl']=99
        xs=(pages.enc(obj),)
    clock=[base]
    def tick():return clock[0]
    def pause(s): clock[0]+=round(s*1000)
    def read(cur):
        j=len(counter)
        demand((j==0 and cur is None)or(j==1 and cur==pages.CURSOR))
        counter.append(j)
        clock[0]+=414
        if j==length-1:
            if outcome=='blocked':raise visit.Reject('restricted')
            if outcome=='late':clock[0]+=40000
            if outcome=='bad':return b'no',[],[]
        return xs[j],[pages.date((clock[0]-pages.BASE)//1000)],['12']
    log=dict(attempts=0,pages=[],experiment='PIP-237',attribution='Raydium API v3',
        service_terms=receipt.TERMS,documentation=receipt.DOC,research_only=True,private=True,
        row_time_verified=False,source_sha256='a'*64,claim_sha256='b'*64)
    result=visit.produce(log,read,lambda:None,tick,tick,pause)
    demand(len(counter)==length)
    demand(result['status']==('stopped' if outcome!='ok'else 'one_page_only' if length==1 else 'two_pages'))
    return result,base
def assign(x,path,value):
    parts=path.split('.')
    for h in parts[:-1]:x=x[int(h) if h.isdigit()else h]
    x[parts[-1]]=value
def main():
    count=0;accepted=0
    for n in (1,2):
        for status in ('ok','blocked','late','bad'):
            result,start=example(n,status)
            proof=receipt.review(result,start)
            demand(proof['result']==('verified_summary_only' if status=='ok'else 'verified_stop'))
            accepted+=1
    single,start=example(1,'ok',True)
    demand(receipt.review(single,start)['distinct_base_mints']==0)
    accepted+=1
    good,start=example()
    changes={
       'pages.0.sent_ms':start-3,'pages.1.received_ms':start+80000,'pages.0.transport_ms':19000,
       'pages.0.bytes':13_000_000,'pages.0.rows':1001,'pages.1.body_sha256':'none','pages.0.available_next':False,
       'pages.0.effective_ms':start+1,'pages.0.forms':{},'pages.0.page':True,
       'total_ms':0,'oldest_transport_ms':0,'assessed_ms':start-1,'complete_ms':start+200000,'more_available':True,
       'attempts':1,'approved':1,'eligible_to_trade':True,'row_time_verified':True,
       'source_sha256':None,'claim_sha256':'x','private':False,'research_only':False,
       'rows':3000,'unique_bases':0,'eligible_pools':2001,'quotes':{},
       'duplicate_pool_ids':1,'mints_with_shared_symbol':1,'reported_time_unknown':0,'missing_evidence':[],
       'shortlist.0.pool':good['shortlist'][1]['pool'],'shortlist.0.mint':good['shortlist'][1]['mint'],
       'shortlist.0.quote_mint':'x','shortlist.0.tvl':'10000','shortlist.0.volume_24h':'999',
       'shortlist.0.token_program':'invented','shortlist.0.observation_ms':start-200000,'shortlist.0.symbol':'<evil>',
       'shortlist.0.ambiguous_symbol':False,'shortlist':[],'unknown_field':'bad'}
    rejected=[]
    for k,v in changes.items():
        row=copy.deepcopy(good)
        assign(row,k,v)
        try:receipt.review(row,start)
        except ValueError:rejected.append(k)
        else:raise RuntimeError('tampered receipt accepted '+k)
    bad,start=example(2,'blocked')
    bad['rows']=1000
    try:receipt.review(bad,start)
    except ValueError:rejected.append('false_partial')
    else:raise RuntimeError('yielded partial coverage')
    demand(not blocked)
    target=HERE/('Checks-'+receipt.digest(receipt.get(HERE.parent/'visit.py'))[:12]+'.json')
    report=dict(synthetic=True,accepted=accepted,changes_rejected=len(rejected),rejected=rejected,
                files={p.name:receipt.digest(receipt.get(p)) for p in (
                    Path(__file__),HERE/'receipt.py',HERE.parent/'visit.py',HERE.parent/'screen.py',HERE/'fixtures.py',HERE/'pages.py')})
    b=receipt.encode(report)
    if not target.exists():
        with target.open('xb')as out:out.write(b)
    demand(receipt.get(target)==b)
    print('verified',target.name,accepted,len(rejected),receipt.digest(b))
if __name__=='__main__':
    demand(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12) and __debug__)
    main()
