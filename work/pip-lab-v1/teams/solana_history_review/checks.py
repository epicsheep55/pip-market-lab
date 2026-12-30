"""PIP-95. Pure validation of resident public bytes. No application or producer imports."""
from collections import Counter
from datetime import date,datetime,UTC
import csv,hashlib,io,re,sys,zipfile

SYMBOLS=('JUPUSDT','PYTHUSDT','RAYUSDT')
MONTHS=tuple(f'{y}-{m:02d}' for i in range(33) for y,m in [(2024+(i+2)//12,(i+2)%12+1)])
H=3600
FIRST=1709251200
STOP=1796083200
SPLIT=1735689600
SCALE=10**24
HEADER=b'symbol,utc,open,high,low,close\n'
ZIP_LIMIT=250_000
MEMBER_LIMIT=350_000
CODE=re.compile('[0-9a-f]{64}')
UNSIGNED=re.compile('[0-9]{1,18}')
ORDINARY=re.compile(r'[0-9]{1,20}(?:[.][0-9]{1,24})?')
PRICE=re.compile(r'[0-9]{1,20}(?:[.][0-9]{1,8})?')


class Failure(ValueError):pass
def check(flag,key):
    if not flag:raise Failure(key)
def sha(b):return hashlib.sha256(b).hexdigest()
def calendar(ym):
    check(ym in MONTHS,'outside calendar')
    initial=date.fromisoformat(ym+'-01')
    upper=initial.replace(year=initial.year+(initial.month==12),month=initial.month%12+1)
    start,stop=((point-date(1970,1,1)).days*86400 for point in (initial,upper))
    return start,stop,(1_000 if start<SPLIT else 1_000_000)
def filename(symbol,ym):
    check(symbol in SYMBOLS and ym in MONTHS,'symbol or month')
    return symbol+'-1h-'+ym+'.zip'


def scaled(value,price=False):
    """Independent fixed-point conversion. No float parsing or rounding."""
    check((PRICE if price else ORDINARY).fullmatch(value) is not None,'decimal precision or form')
    whole,_,fraction=value.partition('.')
    return int(whole+fraction.ljust(24,'0'))


def quality(fields):
    op,high,low,close,base,quote,bought,paid=[scaled(fields[k]) for k in (1,2,3,4,5,7,9,10)]
    if not (0<low<=op<=high and low<=close<=high):return 'price'
    if min(base,quote,int(fields[8]))<=0:return 'inactive'
    if bought>base or paid>quote or (bought==0)!=(paid==0):return 'takers'
    for amount,value,reason in [(base,quote,'turnover'),(bought,paid,'taker_turnover')]:
        if value*1000*SCALE<999*amount*low or value*1000*SCALE>1001*amount*high:
            return reason
    return ''


def unpack(symbol,month,body,proof):
    name=filename(symbol,month)
    check(60<=len(body)<=ZIP_LIMIT and 70<=len(proof)<=256,'archive or checksum length')
    check(re.fullmatch(sha(body).encode()+rb'[ \t]+'+re.escape(name.encode())+rb'[ \t\r\n]*',proof),
          'invalid companion checksum')
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            check(len(z.filelist)==1,'member count')
            member=z.filelist[0]
            check(member.filename==member.orig_filename==name.removesuffix('.zip')+'.csv','member name')
            check(not member.is_dir() and 0<member.file_size<=MEMBER_LIMIT and not member.flag_bits&1,
                  'member bounds')
            check((member.external_attr>>16)&0o170000!=0o120000,'symbolic link')
            with z.open(member) as stream:
                raw=stream.read(MEMBER_LIMIT+1)
                check(len(raw)==member.file_size and stream.read(1)==b'','raw size')
    except (zipfile.BadZipFile,RuntimeError,NotImplementedError,OverflowError,EOFError) as err:
        raise Failure('archive structure or CRC') from err
    return raw


def decode(symbol,month,body,proof):
    """One month at a time. Mark intersecting closed intervals with a sweep."""
    begin,end,unit=calendar(month)
    step=H*unit
    raw=unpack(symbol,month,body,proof)
    capacity=(end-begin)//H
    intervals=[]
    active={}
    dirty=set()
    try:
        for j,fields in enumerate(csv.reader(io.StringIO(raw.decode('ascii'),newline=''),strict=True)):
            check(j<capacity and len(fields)==12,'raw row or field count')
            check(all(UNSIGNED.fullmatch(fields[k]) for k in (0,6,8)),'unsigned integer field')
            a,b=int(fields[0]),int(fields[6])
            check(begin*unit<=a<=b<end*unit and b-a<step,'month, unit or duration')
            check(not intervals or a>intervals[-1][0],'duplicate or reversed open')
            active={k:v for k,v in active.items() if v>=a}
            if active:
                dirty.update(active)
                dirty.add(j)
            active[j]=b
            intervals.append((a,b,tuple(fields[1:5]),quality(fields)))
    except (UnicodeError,csv.Error) as err:raise Failure('CSV encoding or grammar') from err
    check(intervals,'empty month')
    gaps=dict.fromkeys(range(begin,end,H),'no_aligned_open')
    dropped=Counter()
    valid=[]
    for j,(a,b,price,reason) in enumerate(intervals):
        if j in dirty:reason='overlap'
        elif a%step:reason='off_hour'
        elif b-a!=step-1:reason='truncated'
        if reason:
            dropped[reason]+=1
            if a%step==0:gaps[a//unit]=reason
            continue
        for p in price:scaled(p,True)
        valid.append((symbol,a//unit,price))
        del gaps[a//unit]
    check(len(intervals)==len(valid)+dropped.total(),'raw accounting')
    check(len(gaps)+len(valid)==capacity,'hour accounting')
    info=dict(file=filename(symbol,month),sha256=sha(body),zip_bytes=len(body),proof_sha256=sha(proof),
              member_sha256=sha(raw),expected=capacity,bars=len(intervals),usable=len(valid),missing=len(gaps),
              discarded=dict(dropped),first_open=intervals[0][0],last_close=intervals[-1][1],unit=unit)
    return valid,info,gaps


class Compare:
    def __init__(self,rows):
        self.rows=iter(rows)
        self.previous=None
        self.n=0
        self.length=0
        self.hash=hashlib.sha256()
        self.exact=hashlib.sha256(HEADER)
        self.eight=hashlib.sha256(HEADER)
        self.forms=Counter()
        check(self.pull()==HEADER,'CSV header')
    def pull(self):
        line=next(self.rows,None)
        check(isinstance(line,bytes) and line.isascii() and line.endswith(b'\n') and b'\r' not in line
              and line.count(b'\n')==1 and len(line)<=160,'missing, oversized or non-LF line')
        self.length+=len(line)
        self.hash.update(line)
        return line
    def append(self,records):
        for name,sec,price in records:
            check(name in SYMBOLS and type(sec)==int and FIRST<=sec<STOP and sec%H==0,'expected slot')
            key=(name,sec)
            check(self.previous is None or self.previous<key,'nonascending expected output')
            self.previous=key
            line=self.pull()
            f=line[:-1].decode('ascii').split(',')
            check(len(f)==6 and f[:2]==[name,str(sec)],'published symbol or open mismatch')
            exact=[]
            for field,(given,required) in enumerate(zip(f[2:],price,strict=True),2):
                v=scaled(required,True)
                check(scaled(given,True)==v>0,'published price mismatch')
                exact.append(f'{v//SCALE}.{(v%SCALE)//10**16:08d}')
            actual=','.join([name,str(sec),*price]).encode()+b'\n'
            standardized=','.join([name,str(sec),*exact]).encode()+b'\n'
            self.exact.update(actual)
            self.eight.update(standardized)
            self.forms['as_source' if line==actual else 'fixed_8' if line==standardized else 'numeric_only']+=1
            self.n+=1
    def finish(self):
        check(next(self.rows,None) is None,'extra published row')
        return dict(sha256=self.hash.hexdigest(),length=self.length,rows=self.n,
                    exact_source=self.exact.hexdigest(),fixed_eight=self.eight.hexdigest(),
                    form=dict(self.forms))


def time_ranges(times):
    series=[]
    for sec in sorted(times):
        if not series or series[-1][1]!=sec:series.append([sec,sec+H])
        else:series[-1][1]+=H
    return series


def readout(stream,fetch):
    """fetch returns a verified bundle or a checked type of absence. No implicit data reads."""
    compare=Compare(stream)
    groups={}
    records={}
    masks=Counter()
    flags=Counter()
    rollup={}
    for rank,symbol in enumerate(SYMBOLS):
        gaps={}
        raw=Counter()
        coverage=Counter()
        prior_stop=None
        by_precision=Counter()
        for ym in MONTHS:
            name=filename(symbol,ym)
            lo,hi,unit=calendar(ym)
            coverage['hours']+=(hi-lo)//H
            bundle=fetch(symbol,ym)
            if isinstance(bundle,str):
                check(bundle in ('checksum','archive'),'unconfirmed missing file')
                gaps.update(dict.fromkeys(range(lo,hi,H),'absent_'+bundle))
                records[name]=dict(missing=bundle)
                coverage['missing_months']+=1
                continue
            valid,info,missing=decode(symbol,ym,*bundle)
            lower=info['first_open']*(1_000_000//unit)
            check(prior_stop is None or prior_stop<=lower,'cross-month overlap')
            prior_stop=(info['last_close']+1)*(1_000_000//unit)
            records[name]=info
            coverage.update(files=1,active=len(valid),dropped=sum(info['discarded'].values()))
            by_precision['ms' if unit==1000 else 'us']+=len(valid)
            raw.update(info['discarded'])
            gaps.update(missing)
            compare.append(valid)
        check(coverage['hours']==24120==coverage['active']+len(gaps),'asset totals')
        groups[symbol]=dict(coverage)
        for sec in gaps:flags[sec]|=1<<rank
        rollup[symbol]=dict(usable_by_timestamp_unit=dict(by_precision),invalid_rows=dict(raw),
                          missing_hours=len(gaps),missing_reasons=dict(Counter(gaps.values())),
                          missing_ranges_half_open=time_ranges(gaps))
    for sec in range(FIRST,STOP,H):masks[str(flags[sec])]+=1
    csv_result=compare.finish()
    check(sum(int(k).bit_count()*v for k,v in masks.items())+csv_result['rows']==72360,'matrix totals')
    return dict(csv=csv_result,months=records,coverage=groups,quality=rollup,missing_bits=dict(masks))


def audit_trail(history,expected,start,end):
    """Expected items identify each planned request once, including absent slots."""
    num=completed=retries=0
    gaps=[]
    wall=[]
    drift=[]
    previous=None
    status=Counter()
    check(type(start)==type(end)==int and 0<start<=end,'invalid transfer span')
    requests=iter(history)
    for name,code,n,digest in expected:
        for attempt in range(1,4):
            row=next(requests,None)
            check(isinstance(row,dict) and row.get('name')==name and
                  type(row.get('attempt'))==int and row['attempt']==attempt,'transfer filename or attempt')
            a,b,gap=(row.get(k) for k in ('at','end','gap_us'))
            check('gap_us' in row and type(a)==type(b)==int and start<=a<=b<=end,'transfer time')
            if previous is None:check(gap is None,'initial gap')
            else:
                check(a>=previous[1] and type(gap)==int and gap>=1650000,'nonserial or rushed request')
                if attempt>1:check(gap>=3_000_000*(attempt-1),'retry backoff')
                gaps.append(gap)
                wall.append(a-previous[0])
                drift.append(abs(a-previous[0]-gap*1000))
            previous=(a,b)
            num+=1
            rc=row.get('code')
            check(rc is None or type(rc)==int,'invalid response status')
            status[str(rc)]+=1
            if 'issue' in row:
                check(attempt<3 and rc in (None,200,500,502,503,504) and type(row['issue'])==str
                      and re.fullmatch(r'[A-Za-z]+(?:Error|Timeout|Exception)',row['issue'])
                      and not {'sha','length'}.intersection(row),'invalid retry')
                retries+=1
                continue
            check(rc==code and code in (200,404),'unmatched final status')
            if code==200:
                check(type(row.get('length')) is int and 0<row['length']<=(256 if name.endswith('.CHECKSUM') else ZIP_LIMIT)
                      and type(row.get('sha')) is str and CODE.fullmatch(row['sha']),'transfer byte metadata')
                if digest is not None:check((row['length'],row['sha'])==(n,digest),'transfer bytes differ')
                else:check(name.endswith('.CHECKSUM') and n is None,'unretained payload')
            else:check(not {'sha','length'}.intersection(row),'missing response has bytes')
            completed+=1
            break
    check(next(requests,None) is None and num==completed+retries,'unaccounted transfer')
    return dict(requests=num,completed=completed,retries=retries,status=dict(status),
                minimum_gap_us=min(gaps,default=None),minimum_wall_ns=min(wall,default=None),
                maximum_wall_vs_monotonic_difference_ns=max(drift,default=None))
