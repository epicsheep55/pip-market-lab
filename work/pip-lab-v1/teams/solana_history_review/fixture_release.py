"""In-memory publication checks. Does not instantiate the published-file accessor."""
from pathlib import Path
from types import SimpleNamespace
import copy,runpy,sys,unittest,json

HERE=Path(__file__).resolve().parent
p=SimpleNamespace(**runpy.run_path(str(HERE/'publication.py')))
invent=SimpleNamespace(**runpy.run_path(str(HERE/'fixtures.py')))
assert sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
GROUP=('JUPUSDT','PYTHUSDT','RAYUSDT')
BASE=1709251200
MONTHS=[f'{y:04d}-{m:02d}' for y in (2024,2025,2026) for m in range(1,13) if 202403<=100*y+m<=202611]


class Memory:
    def __init__(self):
        self.data={('producer',name):('fixture '+name).encode() for name in p.FILES}
        self.data['team','Seal.json']=b'fictional protocol'
        sources={k:p.digest(self.data['producer',k]) for k in p.FILES}
        self.plan=dict(at=10**17,data=dict(sources=sources,groups=dict(three=GROUP),dates=MONTHS,
                       code=p.digest(self.data['team','Seal.json']),found={}))
        self.trail=[]
        self.files=[]
        self.csv=[b'symbol,utc,open,high,low,close\n']
        timestamp=BASE
        valid={}
        for j,ym in enumerate(MONTHS):
            days=28 if ym.endswith('02') else 30 if int(ym[-2:]) in (4,6,9,11) else 31
            unit=1000 if j<10 else 10**6
            for symbol in GROUP:
                name=symbol+'-1h-'+ym+'.zip'
                old=j==0 and symbol==GROUP[0]
                group='macro' if old else 'new'
                row=dict(symbol=symbol,month=ym,folder=group)
                fields=invent.bar(origin=timestamp,factor=unit)
                z,proof=invent.package([fields],symbol=symbol,ym=ym)
                if old:self.plan['data']['found'][name]=dict(folder='macro',sha256=p.digest(z),proof=p.digest(proof))
                if j==0 and not old:
                    missing_pair=symbol==GROUP[2]
                    row.update(status='missing',http=404,missing='archive' if missing_pair else 'checksum')
                    self.register(name+'.CHECKSUM',proof if missing_pair else None)
                    if missing_pair:self.register(name,None)
                else:
                    if not old:
                        self.register(name+'.CHECKSUM',proof)
                        self.register(name,z)
                    self.data[group,name]=z
                    self.data[group,name+'.CHECKSUM']=proof
                    row.update(status='verified',info=dict(file=name,sha256=p.digest(z),zip_bytes=len(z),
                          proof_sha256=p.digest(proof),member_sha256=p.digest((','.join(fields)+'\n').encode()),
                          expected=days*24,bars=1,usable=1,missing=days*24-1,discarded={},
                          first_open=timestamp*unit,last_close=(timestamp+3600)*unit-1,unit=unit))
                    valid[symbol,timestamp]=invent.string_line(symbol,timestamp)
                self.files.append(row)
            timestamp+=days*86400
        assert timestamp==1796083200
        self.csv.extend(valid[k] for k in sorted(valid))
        self.coverage={k:dict(hours=24120,files=33 if k==GROUP[0] else 32,active=33 if k==GROUP[0] else 32,dropped=0)
                       for k in GROUP}
        for k in GROUP[1:]:self.coverage[k]['missing_months']=1
    def register(self,name,body):
        t=10**18+1680000000*len(self.trail)
        record=dict(name=name,at=t,end=t+12000000,gap_us=1680000 if self.trail else None,attempt=1)
        if body is None:record.update(code=404)
        else:record.update(code=200,length=len(body),sha=p.digest(body))
        self.trail.append(record)
    def rehash(self):
        for row in self.files:
            name=row['symbol']+'-1h-'+row['month']+'.zip.json'
            self.data['new',name]=p.canonical(row)
        self.data['producer','Source-design.json']=a=p.canonical(self.plan)
        app=dict(start=10**18,end=self.trail[-1]['end'],files=self.files,count=len(self.files),pin=p.digest(a),trail=self.trail)
        self.data['producer','Downloads.json']=b=p.canonical(app)
        stream=b''.join(self.csv)
        outputs=dict(file='three.csv',length=len(stream),sha256=p.digest(stream),coverage=self.coverage)
        final=dict(source=p.digest(a),downloads=p.digest(b),code=self.plan['data']['code'],groups=dict(three=outputs))
        self.data['producer','Prepared.json']=c=p.canonical(final)
        return dict(source=p.digest(a),downloads=p.digest(b),prepared=p.digest(c),output=p.digest(stream))
    def read(self,group,name,limit):
        match=self.data[group,name]
        assert 0<len(match)<=limit
        return match
    def names(self):return {name for group,name in self.data if group=='new'}
    def lines(self):return iter(self.csv)


class Publication(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base=Memory()
    def setUp(self):self.study=copy.deepcopy(self.base)
    def must_fail(self):self.assertRaises(p.C.Failure,p.audit,self.study,self.study.rehash())
    def test_publication(self):
        r=p.audit(self.study,self.study.rehash())
        self.assertEqual(r['transfers']['requests'],195)
        self.assertEqual(r['transfers']['reused'],1)
        self.assertEqual(r['transfers']['verified'],97)
        self.assertEqual(r['computed']['csv']['rows'],97)
        self.assertEqual(r['computed']['missing_bits'],{'0':32,'6':1,'7':24087})
    def test_method(self):
        self.study.data['team','Seal.json']+=b'x'
        self.must_fail()
    def test_old_cache(self):
        next(iter(self.study.plan['data']['found'].values()))['proof']='0'*64
        self.must_fail()
    def test_wrong_digest(self):
        pins=self.study.rehash()
        for field in pins:
            self.assertRaises(p.C.Failure,p.audit,self.study,{**pins,field:'0'*64})
    def test_slot_order(self):
        self.study.files[15],self.study.files[16]=self.study.files[16],self.study.files[15]
        self.must_fail()
    def test_duplicate_slots(self):
        self.study.files[45]=self.study.files[46]
        self.must_fail()
    def test_rehashed_semantic_corruption(self):
        self.study.files[36]['info']['bars']=2
        self.must_fail()
    def test_false_absence(self):
        self.study.files[1]['http']=503
        self.must_fail()
    def test_unknown_file(self):
        self.study.data['new','unexpected.zip']=b'!'
        self.must_fail()
    def test_transfer_rewrite(self):
        self.study.trail[-5]['length']+=1
        self.must_fail()
    def test_transfer_rush(self):
        self.study.trail[8]['gap_us']=1000
        self.must_fail()
    def test_transfer_forgotten(self):
        self.study.trail.pop(6)
        self.must_fail()
    def test_extra_transfer(self):
        self.study.trail.append(self.study.trail[-1])
        self.must_fail()
    def test_changed_sidecar(self):
        pins=self.study.rehash()
        self.study.data['new','PYTHUSDT-1h-2025-03.zip.json']+=b' '
        self.assertRaises(p.C.Failure,p.audit,self.study,pins)
    def test_wrong_coverage(self):
        self.study.coverage[GROUP[0]]['hours']-=1
        self.must_fail()
    def test_value_changed(self):
        self.study.csv[4]=self.study.csv[4].replace(b'1.00000001',b'1.00000002')
        self.must_fail()
    def test_filled_hole(self):
        self.study.csv.insert(2,invent.string_line(GROUP[0],BASE+3600))
        self.must_fail()
    def test_bad_symbol_order(self):
        self.study.csv[5],self.study.csv[6]=self.study.csv[6],self.study.csv[5]
        self.must_fail()


if __name__=='__main__':
    assert sys.argv[1:] in ([],['--record'])
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Publication)
    result=unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful() or result.skipped:raise SystemExit(1)
    h={x:p.digest((HERE/x).read_bytes()) for x in ['publication.py','fixture_release.py','Fixtures.json']}
    receipt=dict(tests=result.testsRun,source=h,scope='in-memory synthetic transfer and publication only')
    data=(json.dumps(receipt,sort_keys=True,indent=2)+'\n').encode()
    dest=HERE/'Release-fixtures.json'
    if sys.argv[1:]:
        with dest.open('xb') as f:f.write(data)
    assert dest.read_bytes()==data
    print(p.digest(data))
