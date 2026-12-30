"""Local synthetic packets only. Never write to the measured or published folders."""
import tempfile,unittest,contextlib,io
from pathlib import Path
import verify as v
import night_source as n
r,w,c,a=n.load_theory(v.PIN)
import test_periods as demo
def mock(kind):
    frames=[demo.fake(i)for i in range(4)]
    for i,page in enumerate(frames):
        for j,x in enumerate(page):
            packet=x['packet'];packet['cycle']+=i*4
            for t in packet['teams']:t['rounds']=packet['cycle']
            event=demo.item(x)['at']
            for z,team,title,value,score in [(1,'networks','CX',1.45,12),(4,'ai','PX',3,11),(5,'infrastructure','TX',2,10)]:
                b=demo.group(x,z)
                v.need(b['key']==team)
                asks=[value,value*.997,value*1.01,value*[1.07,1.006,1.5,.92][i]][:]
                tick=1 if title=='CX'else .92
                if kind=='gain'and j==3:asks[3]=value*1.03
                b['rows']=[demo.token(team,event,title,score,asks[j],.42 if title=='CX'and kind=='eligible'else 5),
                           demo.token(team,event,title+'B',9,value*tick)]
                if kind=='weak' and title=='CX':b['rows'][1]['volume']=2
                if kind=='unknown'and title=='CX':b['rows'][0]['min_order']=None
                if kind=='solo':b['rows'].pop()
                if kind=='unpriced' and j==1 and title=='PX':b['rows'].pop(0)
                b['count']=len(b['rows'])
            if kind=='single'and j==0:
                for z in [1,4,5]:
                    b=demo.group(x,z);b['rows']=[];b['count']=0
            if kind=='empty'and j==0:
                for b in packet['teams']:b['rows']=[];b['count']=0
            if kind=='restart' and j==3 and i==3:packet['started']+=710
            if kind=='repeated' and j==1:packet['cycle']-=1
            packet['coins']=sum(t['count']for t in packet['teams'])
            x['digest']=n.sha(n.enc(packet))
            if any((kind=='first' and j==0 and i==0,kind=='missing' and j==3 and i==3,
                    kind=='middle'and j==2,kind=='early'and j==1)):
                page[j]=dict(i=i,j=j,state='missing')
    return frames
def example(kind):
    frames=mock(kind)
    rows=[];sources=[];history=[];f={}
    for i,page in enumerate(frames):
        rows.append(demo.rec(page))
        sources.append([dict(state=x['state'],digest=x.get('digest'),reason=None) for x in page])
        receipt=v.enc(dict(pin=v.ORIGINAL,through=i+1,sources=sources,records=rows,summary=r.make(rows),previous=history))
        history.append(v.digest(receipt));f[f'Period-{i+1}.json']=receipt
    data=[n.one(r,c,i,[page[0],page[1],frames[-1][3]])for i,page in enumerate(frames)]
    inputs=v.enc(dict(secondary=v.PIN,original=v.ORIGINAL,release=history[-1],data=data))
    f.update({'Pairs.json':inputs,'Result.json':v.enc(dict(inputs=v.digest(inputs),output=n.evaluate(data)))})
    return f
def proof(extras):
    result=dict(extras)
    result['audit.py']=v.raw(n.SOURCE/'audit.py')
    for k in v.NAMES:
        if k not in result:result[k]=v.raw(n.HERE/k)
    result['SHA256SUMS']=v.sums(result)
    return result
def local(f):
    with tempfile.TemporaryDirectory()as tmp:
        p=Path(tmp).resolve()
        for name,d in f.items():(p/name).write_bytes(d)
        with contextlib.redirect_stdout(io.StringIO()):
            v.manifest(p)
            return v.verify(p)
CASES=('gain','ordinary','weak','unknown','solo','unpriced','single','empty','restart','repeated','first','missing','middle','early','eligible')
class Examples(unittest.TestCase):
    def test_missing_with_exact_boundary(self):
        import test_night as y
        sample=y.hand(0)
        sample['entries'][0]['volume']='600'
        del sample['prices'][1]['BBUSDT']
        z=n.assess(sample,0)
        self.assertEqual(z['timing'],'met')
        self.assertTrue(z['checks']['close_match'])
        self.assertIsNone(z['checks']['extra'])
        self.assertEqual(z['selection'],'unknown')
    def test_missing_beyond_boundary(self):
        import test_night as y
        sample=y.hand(0)
        sample['entries'][0]['volume']='600.000001'
        del sample['prices'][1]['BBUSDT']
        z=n.assess(sample,0)
        self.assertEqual(z['timing'],'met')
        self.assertFalse(z['checks']['close_match'])
        self.assertIsNone(z['checks']['extra'])
        self.assertEqual(z['selection'],'failed')
    def test_bad_manifest(self):
        f=proof(example('ordinary'));f['Guide.md']+=b' '
        with self.assertRaises(ValueError):local(f)
    def test_primary_changed(self):
        f=example('ordinary');f['Period-1.json']+=b' '
        with self.assertRaises(ValueError):local(proof(f))
    def test_changed_early(self):
        f=example('ordinary');x=v.parse(f['Pairs.json'])
        q=x['data'][1]['prices'][0]['CXUSDT']
        q['bid']=str(float(q['bid'])*.98)
        f['Pairs.json']=v.enc(x)
        f['Result.json']=v.enc(dict(inputs=v.digest(f['Pairs.json']),output=n.evaluate(x['data'])))
        with self.assertRaisesRegex(ValueError,'different price'):local(proof(f))
    def test_bad_result(self):
        f=example('ordinary');x=v.parse(f['Result.json']);x['output']['outputs'][0]['limits']['fits']=3
        f['Result.json']=v.enc(x)
        with self.assertRaisesRegex(ValueError,'calculation'):local(proof(f))
    def test_bad_clock(self):
        f=example('ordinary');x=v.parse(f['Pairs.json']);x['data'][0]['clocks'][0]['sent']+=.01
        f['Pairs.json']=v.enc(x)
        f['Result.json']=v.enc(dict(inputs=v.digest(f['Pairs.json']),output=n.evaluate(x['data'])))
        with self.assertRaisesRegex(ValueError,'clock mismatch'):local(proof(f))
    def test_bad_rule(self):
        f=proof(example('ordinary'));del f['SHA256SUMS']
        f['night_rule.py']+=b' ';f['SHA256SUMS']=v.sums(f)
        with self.assertRaisesRegex(ValueError,'night_rule'):local(f)
    def test_unsafe_number(self):
        for u in (b'{"a":1,"a":2}',b'{"x":NaN}',b'{"n":Infinity}'):
            with self.assertRaises(ValueError):v.parse(u)
def apply(case):
    def check(self):
        first=local(proof(example(case)))['outputs'][0]
        self.assertEqual(first['hours'],16)
        if case=='gain':self.assertEqual(first['selection'],'met')
        if case=='solo':self.assertEqual(first['scenarios'][0]['matched'],False)
        if case=='missing':self.assertEqual(first['clock'],'missing')
        if case=='eligible':self.assertEqual(first['limits']['fits'],1)
        if case=='empty':self.assertEqual(first['counts']['choices'],0)
        if case=='single':self.assertEqual(first['counts']['choices'],1)
        if case=='middle':self.assertEqual(first['clock'],'verified')
        if case=='first':self.assertEqual(first['entry'],False)
        if case=='unknown':self.assertEqual(first['limits']['unknown'],1)
        if case=='weak':self.assertFalse(first['checks']['close_match'])
        if case=='unpriced':self.assertIsNone(first['scenarios'][0]['late'])
        if case=='restart':self.assertEqual(first['clock'],'restart')
        if case=='repeated':self.assertEqual(first['clock'],'sequence')
    setattr(Examples,'test_'+case,check)
for case in CASES:apply(case)
if __name__=='__main__':unittest.main()
