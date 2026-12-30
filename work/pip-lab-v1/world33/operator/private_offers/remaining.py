"""One observation of public company submission history for seven known Form C filers."""
import hashlib, http.client, json, re, sys, time
from datetime import datetime, UTC
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECTED = HERE.parents[1]/"crowd/first/rows.jsonl"
KNOWN = "ebd3ed5a6eafae8d223a5c6c6bfd085fe5cd688f76b03a315be243c9d3556ac2"
def require(ok):
    if not ok:
        raise ValueError("Unexpected format or change to sample")
def utc():
    return datetime.now(UTC).isoformat(timespec='seconds').replace('+00:00','Z')
def sha(data):
    return hashlib.sha256(data).hexdigest()
def sample():
    original = PROJECTED.read_bytes()
    require(sha(original)==KNOWN)
    rows=[r for r in map(json.loads,original.splitlines()) if r['revenue_share']]
    require(len(rows)==7 and len({v['cik'] for v in rows})==7)
    return rows
def get(cik):
    require(re.fullmatch('[0-9]{10}',cik))
    path='/submissions/CIK'+cik+'.json'
    record=dict(cik=cik,source='https://data.sec.gov'+path,requested=utc(),records=[])
    conn=http.client.HTTPSConnection('data.sec.gov',timeout=13)
    try:
        conn.request('GET',path,headers={'User-Agent':'Pip-Research/1.0 (automated personal analysis of seven named public crowdfunding filing histories)',
              'Accept':'application/json','Accept-Encoding':'identity','Connection':'close'})
        response=conn.getresponse()
        record.update(status=response.status)
        if response.status==200:
            require(response.getheader('Content-Encoding','identity')=='identity')
            raw=response.read(1048577)
            require(0<len(raw)<=1048576)
            record.update(sha256=sha(raw),bytes=len(raw))
            public=json.loads(raw)
            require(int(public['cik'])==int(cik))
            recent=public['filings']['recent']
            keep=('accessionNumber','filingDate','form','fileNumber','primaryDocument')
            require(len(set(len(recent[k]) for k in keep))==1)
            for row in zip(*(recent[k] for k in keep),strict=True):
                a,date,form,num,name=row
                if not re.fullmatch('C(?:/A|-W|/A-W|-U|-U/A|-U-W|-AR|-AR/A|-TR)?',form):continue
                if date<'2026-07-01' or date>record['requested'][:10]:continue
                require(re.fullmatch('[0-9]{10}-[0-9]{2}-[0-9]{6}',a))
                require(re.fullmatch('[0-9-]{10}',date))
                require(re.fullmatch('(?:xslC_[A-Za-z0-9_]{1,30}/)?[A-Za-z0-9_.-]{1,128}',name))
                require(re.fullmatch('[A-Za-z0-9-]{0,24}',num))
                record["records"].append(dict(zip(keep,row)))
    except Exception as err:
        record['error']=type(err).__name__
        record['line']=err.__traceback__.tb_lineno
    finally:
        conn.close()
    record['received']=utc()
    return record
if __name__=='__main__':
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    require(sys.argv[1:]==['remaining-six'])
    pending=sample()[1:]
    require(len(pending)==6 and all(v['cik']!='0002147096' for v in pending))
    dest=HERE/'remaining'
    dest.mkdir(exist_ok=False)
    for i,row in enumerate(pending):
        if i:time.sleep(1.5)
        entry=get(row['cik'])
        with (dest/(row['cik']+'.json')).open('x',encoding='utf8') as out:
            json.dump(entry,out,sort_keys=True,indent=2)
            out.write('\n')
        print(row['issuer'],entry.get('status'),entry.get('error'),[(x['form'],x['filingDate'])for x in entry['records']],flush=True)
        if 'error' in entry or entry.get('status') in (401,403,407,429,451,503):
            break
