"""Read local final receipts only. No provider call or order access."""
from pathlib import Path
import sys,hashlib,json,statistics
F=Path(__file__).resolve().parent
T=F.parent/'teams/broad_catalog'
def raw(p):
    assert p.is_file()and p.resolve()==p
    return p.read_bytes()
def h(p):return hashlib.sha256(raw(p)).hexdigest()
def read(p):return json.loads(raw(p))
def build():
    summary=read(T/'Final.json')
    assert h(T/'Final.json')=='852bef8802787267153068f731b46fdedae7eafab7a40a183488219c860a6088'and summary['independent_agreement']is True
    ids=set();keys=set();dur=[];spans=[];ages=[];fresh=[];pages=0;hits=0
    receipts=[]
    for tag,block in summary['visits'].items():
        if block is None:
            assert tag in ('1440','1640')
            continue
        path=T/f'Visit-{tag}.json'
        obs=read(path)
        assert block['status']==obs['status']=='complete'
        assert len(obs['rows'])==2000 and block['source_ms']==obs['finish']-obs['begin']
        assert block['unsynced']==0 and block['attempted']==len(obs['pages'])==20
        assert len({v['id']for v in obs['rows']})==block['screen']['distinct']==2000
        assert block['screen']['collisions']==block['screen']['duplicates']==block['screen']['conflicts']==0
        ids.update(v['id']for v in obs['rows'])
        keys.update((v['id'],v['symbol'],v['slug']) for v in obs['rows'])
        receipts.append(h(path))
        hits+=block['screen']['counts'].get('eligible',0)
        dur.append(block['source_ms']);spans.append(block['sync_span_ms']);ages.append(block['oldest_ms']);fresh.append(block['newest_ms'])
        pages+=block['pages']
    assert len(receipts)==10
    ranges=lambda l:[min(l),statistics.median(l),max(l)]
    return dict(source=summary['attribution'],receipts=receipts,ids=len(ids),identities=len(keys),page_count=pages,
        screens=len(dur),eligible_appearances=hits,read_ms=ranges(dur),clock_span_ms=ranges(spans),
        oldest_ms=ranges(ages),newest_ms=ranges(fresh),final=h(T/'Final.json'))
if __name__=='__main__':
    assert sys.flags.isolated and sys.flags.no_site and __debug__ and sys.version_info[:2]==(3,12)
    assert sys.argv[1:]in (['save'],['verify'])
    x=build();f=F/'Coverage.json'
    b=(json.dumps(x,indent=2,sort_keys=True)+'\n').encode()
    if sys.argv[1]=='save':
        with f.open('xb') as w:w.write(b)
    assert raw(f)==b
    print({k:v for k,v in x.items() if k!='receipts'})
