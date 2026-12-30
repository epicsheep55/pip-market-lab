"""Synthetic account fixtures. No provider or user inputs."""
import base64,unittest
from arrays import *

ADDR=str(old.Pubkey.from_bytes(bytes(range(32))))
def put(raw,i,n,width=4):
    raw[i:i+width]=int(n).to_bytes(width,'little',signed=n<0)
def wrap(raw):
    return dict(owner=PROGRAM,executable=False,space=len(raw),lamports=10**8,
         data=[base64.b64encode(raw).decode(),'base64'])
def blank(start=-600):
    v=bytearray(10240)
    v[:8]=HEADER
    v[8:40]=bytes(range(32))
    put(v,40,start)
    return v
def pbitmap(i):
    return (1<<(i+512)).to_bytes(128,'little')
def actual(start=-600,j=2):
    v=blank(start)
    pos=44+j*168
    put(v,pos,start+j*10)
    put(v,pos+4,-500,16)
    put(v,pos+20,750,16)
    v[10124]=1
    return v
def testread(raw,bit=pbitmap(-1),request=None):
    return read(ADDR,10,-600,request or identity(ADDR,-600),None if raw is None else wrap(raw),bit)

class Check(unittest.TestCase):
    def test_present(self):
        self.assertEqual(testread(actual()),[dict(tick=-580,gross=750,net=-500,orders=False)])
    def test_absent(self):
        for raw in (None,blank()):
            self.assertEqual(testread(raw,bytes(128)),[])
            with self.assertRaises(ValueError):testread(raw)
        with self.assertRaises(ValueError):testread(actual(),bytes(128))
    def test_mismatched_address(self):
        with self.assertRaises(ValueError):testread(actual(),request=identity(ADDR,0))
        with self.assertRaises(ValueError):testread(actual(),request=ADDR)
    def test_malformed(self):
        pos=44+2*168
        for index in (0,8,20,40,44,pos,pos+4,pos+20,pos+156,pos+149,10124,10133,10239):
            invalid=actual()
            invalid[index]^=1
            with self.subTest(index=index):
                with self.assertRaises(ValueError):testread(invalid)
        u=actual()
        put(u,pos+4,-752,16)
        with self.assertRaises(ValueError):testread(u)
    def test_limits(self):
        for i in (124,132):
            v=actual()
            put(v,44+2*168+i,10000,8)
            self.assertTrue(testread(v)[0]['orders'])
            put(v,44+2*168+4,0,16)
            put(v,44+2*168+20,0,16)
            self.assertTrue(testread(v)[0]['orders'])
    def test_maximum(self):
        for i in (-511,0,510):
            r=coordinates(ADDR,i*60,1)
            for j,k in enumerate(r):
                bit=pbitmap(i-1+j)
                s=k['start']
                v=actual(s,0)
                rows=read(ADDR,1,s,k['address'],wrap(v),bit)
                self.assertEqual(rows[0]['tick'],s)
        with self.assertRaises(ValueError):coordinates(ADDR,-30720,1)
        with self.assertRaises(ValueError):coordinates(ADDR,30660,1)
    def test_bank(self):
        v=bytearray(1544)
        put(v,235,10,2);put(v,237,1111,16);put(v,253,Q-1,16);put(v,269,-2)
        v[904:1032]=pbitmap(-1)
        r=coordinates(ADDR,-2,10)
        state=dict(spacing=10,tick=-2,liquidity=1111,sqrt=Q-1)
        bank={ADDR:wrap(v),r[0]['address']:None,r[1]['address']:wrap(actual()),r[2]['address']:wrap(blank(0))}
        b=book(ADDR,state,r,bank)
        self.assertEqual(b,dict(label='checked',low=-1200,high=600,levels=testread(actual())))
        for alternative in (state|dict(sqrt=Q),state|dict(tick=650),state|dict(liquidity=1112)):
            with self.assertRaises(ValueError):book(ADDR,alternative,r,bank)
        with self.assertRaises(ValueError):book(ADDR,state,list(reversed(r)),bank)
        del bank[r[0]['address']]
        with self.assertRaises(ValueError):book(ADDR,state,r,bank)
if __name__=='__main__':unittest.main()
