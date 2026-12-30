"""Single operator lock for the fixed public price bundle."""
import sys, os, tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import checked as c

def lock(folder,ticket):
    with (folder/'Operator.lock').open('xb') as f:
        f.write((ticket+'\n').encode('ascii'))
        f.flush()
        os.fsync(f.fileno())

def practice():
    from test_checked import row,zip_entries
    with tempfile.TemporaryDirectory(dir=c.HERE) as d:
        p=Path(d)
        lock(p,'one')
        try:lock(p,'one')
        except FileExistsError:pass
        else:raise ValueError('duplicate')
    v=row(0);v[8]='4'
    # 10 sold @2, then 6 bought @3, 8 @1.1, 56 @2.2
    c.require(v[1:6]==['2','3','1.1','2.2','80'] and v[7:11]==['170','4','70','150'],'split example')
    r=c.rows('TAOUSDT','2026-08',*zip_entries([v]))
    c.require(r['bars']==1 and r['missing']==743,'fixture')
    print('separate exclusive lock and four-trade split passed')

if __name__=='__main__':
    c.require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site and sys.version_info[:2]==(3,12),'runtime')
    if sys.argv[1:]==['practice']:practice()
    else:
        c.require(len(sys.argv)==3 and sys.argv[1]=='take' and c.re.fullmatch('[a-f0-9]{64}',sys.argv[2]),'command')
        c.seals(sys.argv[2])
        lock(c.HERE,sys.argv[2])
        c.collect(sys.argv[2])
