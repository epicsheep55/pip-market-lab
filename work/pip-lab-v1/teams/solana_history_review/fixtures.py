"""Entirely synthetic generation in memory. No collector, client or real archive path."""
from datetime import datetime,UTC,timedelta
from pathlib import Path
import io,json,runpy,sys,unittest,zipfile
from types import SimpleNamespace

HERE=Path(__file__).resolve().parent
assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert sys.version_info[:2]==(3,12)
def prevent(event,args):
    if event.startswith(('http.','urllib.','socket.','subprocess.','os.system','os.spawn')):
        raise AssertionError('network and process creation disabled')
sys.addaudithook(prevent)
v=SimpleNamespace(**runpy.run_path(str(HERE/'checks.py')))
PAIR='JUPUSDT'
MONTH='2025-01'
T=1735689600
U=1_000_000
H=3600
FIELDS=('1.0000','1.1','0.9','1.00000001')
FULL={}


def bar(n=0,*,origin=T,factor=U,change=None):
    opening=(origin+3600*n)*factor
    fields=[str(opening),*FIELDS,'1000',str(opening+3600*factor-1),'1000','5','500','500','0']
    for k,text in (change or {}).items():fields[k]=str(text)
    return fields


def package(rows,*,symbol=PAIR,ym=MONTH,alternate='',extra=False,link=False,corrupt=False):
    name=f'{symbol}-1h-{ym}.zip'
    raw=rows if type(rows) is bytes else b''.join((','.join(r)+'\n').encode() for r in rows)
    memory=io.BytesIO()
    with zipfile.ZipFile(memory,'w') as z:
        f=zipfile.ZipInfo(alternate or name[:-4]+'.csv')
        if link:f.external_attr=0o120777<<16
        f.compress_type=zipfile.ZIP_STORED if corrupt else zipfile.ZIP_DEFLATED
        z.writestr(f,raw)
        if extra:z.writestr('extra.csv',b'a')
    blob=memory.getvalue()
    if corrupt:blob=blob.replace(b'1.0000,',b'2.0000,',1)
    return blob,(v.sha(blob)+'  '+name+'\n').encode()


def parse(rows,**options):
    return v.decode(PAIR,MONTH,*package(rows,**options))


def string_line(symbol,t,prices=FIELDS):
    return (','.join((symbol,str(t),*prices))+'\n').encode()


def calendar_fixture(missing=False):
    def bundle(symbol,month):
        if missing and month=='2024-03' and symbol!=PAIR:
            return 'archive' if symbol=='PYTHUSDT' else 'checksum'
        d=datetime.fromisoformat(month+'-01T00:00:00+00:00')
        upper=(d+timedelta(days=32)).replace(day=1)
        count=(upper-d).days*24
        factor=1000 if month.startswith('2024-') else 1_000_000
        def lines():
            for hour in range(count):
                if missing and symbol==PAIR and month=='2024-03':
                    if hour==1:continue
                    if hour==2:
                        yield bar(hour,origin=int(d.timestamp()),factor=factor,change={8:0})
                        continue
                yield bar(hour,origin=int(d.timestamp()),factor=factor)
        return package(lines(),symbol=symbol,ym=month)
    def published():
        yield b'symbol,utc,open,high,low,close\n'
        for sym in ['JUPUSDT','PYTHUSDT','RAYUSDT']:
            for pos in range(24120):
                if missing and (sym==PAIR and pos in (1,2) or sym!=PAIR and pos<744):continue
                yield string_line(sym,1709251200+pos*3600)
    return v.readout(published(),bundle)


class Calendar(unittest.TestCase):
    def test_split_and_coverage(self):
        self.assertEqual(v.calendar('2024-03')[0],1709251200)
        self.assertEqual(v.calendar('2024-12')[1:],(T,1000))
        self.assertEqual(v.calendar('2025-01')[0::2],(T,U))
        self.assertEqual(v.calendar('2026-11')[1],1796083200)
        self.assertEqual(len(set(v.MONTHS)),33)
        self.assertEqual(v.SYMBOLS,(PAIR,'PYTHUSDT','RAYUSDT'))
        for m in ('2024-02','2026-12','2025-2'):
            self.assertRaises(v.Failure,v.calendar,m)
    def test_full_99(self):
        output=calendar_fixture()
        self.assertEqual(len(output['months']),99)
        self.assertEqual(output['csv']['rows'],72360)
        self.assertEqual(output['csv']['sha256'],output['csv']['exact_source'])
        self.assertNotEqual(output['csv']['sha256'],output['csv']['fixed_eight'])
        self.assertEqual(output['missing_bits'],{'0':24120})
        for sym in v.SYMBOLS:
            self.assertEqual(output['quality'][sym]['usable_by_timestamp_unit'],{'ms':7344,'us':16776})
        FULL['complete']=output['csv']
    def test_missing_slots_are_not_zeroes(self):
        output=calendar_fixture(True)
        self.assertEqual(output['missing_bits'],{'0':23376,'6':742,'7':2})
        self.assertEqual(output['csv']['rows'],70870)
        self.assertEqual(output['quality'][PAIR]['missing_reasons'],{'no_aligned_open':1,'inactive':1})
        self.assertEqual(output['quality']['PYTHUSDT']['missing_reasons'],{'absent_archive':744})
        self.assertEqual(output['quality']['RAYUSDT']['missing_reasons'],{'absent_checksum':744})
        FULL['with_holes']=output['csv']


class Structural(unittest.TestCase):
    def test_exact_name_and_hash(self):
        z,p=package([bar()])
        for bad,proof in ((z+b'!',p),(z,p.replace(b'JUPUSDT',b'RAYUSDT')),(z,p+b' x'),(z,p[:64])):
            self.assertRaises(v.Failure,v.decode,PAIR,MONTH,bad,proof)
        self.assertRaises(v.Failure,v.decode,'OTHER',MONTH,z,p)
    def test_zip(self):
        for k in ({'alternate':'../x.csv'},{'alternate':'OTHER.csv'},{'extra':True},{'link':True},{'corrupt':True}):
            self.assertRaises(v.Failure,parse,[bar()],**k)
        self.assertRaises(v.Failure,parse,b'0'*350001)
        self.assertRaises(v.Failure,parse,b'\xff')
    def test_counts(self):
        for rows in ([],[bar()[:-1]],[bar()+['0']],[bar()]*745):
            self.assertRaises(v.Failure,parse,rows)
    def test_open_order_and_uniqueness(self):
        for rows in ([bar(),bar()],[bar(2),bar(1)],[bar(),bar(change={6:T*U})]):
            self.assertRaises(v.Failure,parse,rows)
    def test_unit_and_month(self):
        for r in (bar(factor=1000),bar(-1),bar(744),bar(change={6:T*U-1}),
                  bar(change={6:(T+H)*U}),bar(change={0:'1.5'}),bar(change={8:'-1'})):
            self.assertRaises(v.Failure,parse,[r])
    def test_overlapping_outer_and_nested_reports(self):
        r=bar(change={0:T*U+1,6:T*U+2})
        s=bar(change={0:T*U+3,6:T*U+4})
        valid,meta,gaps=parse([bar(),r,s,bar(1)])
        self.assertEqual(meta['discarded'],{'overlap':3})
        self.assertEqual(gaps[T],'overlap')
        self.assertEqual([row[1] for row in valid],[T+H])
    def test_touch_and_truncation(self):
        valid,m,g=parse([bar(change={6:(T+H)*U-2}),bar(1,change={0:(T+H)*U+1}),bar(2)])
        self.assertEqual(m['discarded'],dict(truncated=1,off_hour=1))
        self.assertEqual((g[T],g[T+H]),('truncated','no_aligned_open'))
        self.assertEqual(len(valid),1)
        _,m,_=parse([bar(),bar(change={0:(T+H)*U-1,6:(T+H)*U-1})])
        self.assertEqual(m['discarded'],{'overlap':2})
    def test_price_width(self):
        self.assertRaises(v.Failure,parse,[bar(change={1:'1.000000000'})])
        low=bar(change={1:'0.00000001',2:'0.00000001',3:'0.00000001',4:'0.00000001',
                        7:'0.00001',10:'0.000005'})
        self.assertEqual(parse([low])[0][0][2][0],'0.00000001')
    def test_nonnumeric(self):
        for k in (1,2,3,4,5,7,9,10):
            for value in ('NaN','-1','+1','.5','1.','0e0','1.0.0','','1.'+'0'*25):
                self.assertRaises(v.Failure,parse,[bar(change={k:value})])
    def test_rounded_boundaries(self):
        for col,val in [(7,'899.1'),(7,'1101.1'),(10,'449.55'),(10,'550.55')]:
            self.assertEqual(v.quality(bar(change={col:val})), '')
        for col,val in [(7,'899.099999999999999999999999'),(7,'1101.100000000000000000000001'),
                        (10,'449.549999999999999999999999'),(10,'550.550000000000000000000001')]:
            self.assertEqual(v.quality(bar(change={col:val})),'turnover' if col==7 else 'taker_turnover')
    def test_quality(self):
        for col,val,label in [(3,0,'price'),(1,2,'price'),(4,2,'price'),(8,0,'inactive'),
                              (5,0,'inactive'),(7,0,'inactive'),(9,0,'takers'),(10,0,'takers'),
                              (9,1001,'takers'),(10,1001,'takers')]:
            _,m,g=parse([bar(change={col:val})])
            self.assertEqual((m['discarded'],g[T]),({label:1},label))
        self.assertEqual(v.quality(bar(change={9:0,10:0})),'')


class Output(unittest.TestCase):
    def check_row(self,body,*,header=v.HEADER,repeat=False):
        cmp=v.Compare(iter([header]+body))
        cmp.append([(PAIR,T,FIELDS)]*(2 if repeat else 1))
        return cmp.finish()
    def test_text_and_numeric(self):
        eight=('1.00000000','1.10000000','0.90000000','1.00000001')
        for prices,which in [(FIELDS,'as_source'),(eight,'fixed_8'),(('1',*FIELDS[1:]),'numeric_only')]:
            r=self.check_row([string_line(PAIR,T,prices)])
            self.assertEqual(r['form'],{which:1})
    def test_drift(self):
        line=string_line(PAIR,T)
        for bad in (line[:-1],line[:-1]+b'\r\n',line.replace(b'000001',b'000002'),
                    line.replace(b'1.0000,',b'1.000000000,'),line.replace(b'1.1,',b'11e-1,'),
                    string_line(PAIR,T+1),string_line('PYTHUSDT',T)):
            self.assertRaises(v.Failure,self.check_row,[bad])
        self.assertRaises(v.Failure,self.check_row,[line],header=v.HEADER[:-1]+b'\r\n')
        self.assertRaises(v.Failure,self.check_row,[line,line])
        self.assertRaises(v.Failure,self.check_row,[line,line],repeat=True)
        self.assertRaises(v.Failure,self.check_row,[])


class Transfers(unittest.TestCase):
    def setUp(self):
        name=v.filename(PAIR,MONTH)
        self.z,self.p=package([bar()])
        self.plan=[(name+'.CHECKSUM',200,len(self.p),v.sha(self.p)),(name,200,len(self.z),v.sha(self.z))]
        self.records=[dict(name=n,at=10**12+i*1680000000,end=10**12+i*1680000000+500,
                           gap_us=1680000 if i else None,attempt=1,code=200,length=size,sha=d)
                      for i,(n,rc,size,d) in enumerate(self.plan)]
    def verify(self,r,plan=None):return v.audit_trail(r,plan or self.plan,10**12,2*10**12)
    def test_pair_and_retry(self):
        a,b=self.records
        self.assertEqual(self.verify(self.records)['minimum_gap_us'],1680000)
        r=dict(name=b['name'],at=b['at'],end=b['end'],gap_us=b['gap_us'],attempt=1,issue='ReadTimeout')
        s=dict(r,at=r['at']+3*10**9,end=r['end']+3*10**9,gap_us=3000000,attempt=2,code=503,issue='ReadError')
        last=dict(b,at=s['at']+6*10**9,end=s['end']+6*10**9,gap_us=6000000,attempt=3)
        self.assertEqual(self.verify([a,r,s,last])['retries'],2)
        for altered in (dict(s,code=429),dict(s,gap_us=2999999),dict(s,attempt=1),dict(s,issue='bad')):
            self.assertRaises(v.Failure,self.verify,[a,r,altered,last])
    def test_404(self):
        p,z=self.records
        for r in (p,z):
            r['code']=404
            del r['sha'],r['length']
        self.assertEqual(self.verify([p],[(p['name'],404,None,None)])['completed'],1)
        self.assertRaises(v.Failure,self.verify,[p,z],[(p['name'],404,None,None)])
    def test_rejected(self):
        a,b=self.records
        for opts in ({'code':301},{'gap_us':1649999},{'length':1},{'sha':'0'*64},{'at':a['end']-1},
                     {'name':a['name']},{'attempt':2},{'code':429}):
            self.assertRaises(v.Failure,self.verify,[a,dict(b,**opts)])
        for rows in ([a],[a,b,b],[b,a],[]):
            self.assertRaises(v.Failure,self.verify,rows)


if __name__=='__main__':
    assert sys.argv[1:] in ([],['--record'])
    suites=unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result=unittest.TextTestRunner(verbosity=1).run(suites)
    if not result.wasSuccessful() or result.skipped:raise SystemExit(1)
    names=['Plan.md','checks.py','fixtures.py']
    data=dict(inputs={n:v.sha((HERE/n).read_bytes()) for n in names},
              tests=result.testsRun,synthetic=FULL,scope='in-memory invented archives only')
    out=(json.dumps(data,sort_keys=True,indent=2)+'\n').encode()
    path=HERE/'Fixtures.json'
    if sys.argv[1:]:
        with path.open('xb') as f:f.write(out)
    assert path.read_bytes()==out
    print(v.sha(out))
