"""RFC 9111 conservative receipt age, independently derived from the elapsed intervals."""
import email.utils,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import compare,pages
from seal import enc,sha,need,confirm

def corrected(dates,ages,start,end):
    if not dates or not 0<=end-start<=20000:return None
    if len(dates)!=1 or len(ages)>1 or any(a not in map(str,range(91))for a in ages):return None
    try:obj=email.utils.parsedate_to_datetime(dates[0])
    except (ValueError,TypeError):return None
    origin=int(obj.timestamp())*1000
    if origin-start>5000:return None
    apparent=max(0,end-origin)
    transfer=(end-start)+1000*int(ages[0]if ages else '0')
    age=max(apparent,transfer)
    return end-age if age<=120000 else None

def fresh():
    for label,d,a,s,e,old in pages.times():
        yield label,d,a,s,e,corrected(d,a,s,e)
    for offset in (-120,-90,-1,0,5):
        for age in ([],['0'],['70'],['90']):
            for lag in (0,1,1911,20000):
                d=[pages.date(offset)]
                args=(d,age,pages.BASE,pages.BASE+lag)
                yield f'revised_{offset}_{age}_{lag}',*args,corrected(*args)

def pins():
    return dict(files={k:sha((HERE/k).read_bytes()) for k in (
           'TimeRevision.md','revision.py','compare.py','Score1.json','Score2.json','Seal.json')},
           reference=sha(enc(list(fresh()))),tests=len(list(fresh())))

if __name__=='__main__':
    need(sys.flags.isolated and sys.flags.no_site and __debug__ and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    need(confirm()==compare.PIN)
    p=HERE/'TimeSeal.json'
    if sys.argv[1:]==['freeze']:
        with p.open('xb')as out:out.write(enc(pins()))
        print('pins',sha(p.read_bytes()),len(list(fresh())))
    else:
        need(sys.argv[1:]==['check']and p.read_bytes()==enc(pins()))
        compare.times=fresh
        results=compare.run(True)
        results['revised_timing_pin']=sha(p.read_bytes())
        b=enc(results)
        target=HERE/('Matched-'+results['source']['visit.py'][:12]+'.json')
        if not target.exists():
            with target.open('xb')as out:out.write(b)
        need(target.read_bytes()==b)
        print(target.name,results['checks'],results['differences'],results['failed'][:10],sha(b))
        need(results['differences']==0)
