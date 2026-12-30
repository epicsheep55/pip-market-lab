"""Exercise the export and reconciliation pipeline on invented data. Never read a price archive."""
from pathlib import Path
import tempfile,sys,shutil,math
sys.path.insert(0,str(Path(__file__).resolve().parent))
import study, reconcile
from model import *
with tempfile.TemporaryDirectory(dir=ROOT) as scratch:
    folder=Path(scratch)
    local=folder/'teams'/'sample'
    local.mkdir(parents=True)
    ledger=local/'ledger'
    (local/'independent').mkdir()
    spot=folder/'teams'/'spot_fit_213'
    spot.mkdir()
    name='kucoin_rules.json'
    (spot/name).write_bytes((ROOT.parent/'spot_fit_213'/name).read_bytes())
    bars=folder/'venue_public'
    bars.mkdir()
    for i,s in enumerate(SYMS):
        feed=['epoch,open,high,low,close,volume,turnover']
        opening='100'
        for j,t in enumerate(range(WARM,END,H)):
            closing=str(round(100+8*math.sin((j+7*i)/(11+i)),5))
            turn=150000 if (j+i*3)%43==0 else 1500000
            feed.append(f'{t},{opening},111,91,{closing},{turn/100},{turn}')
            opening=closing
        (bars/(s+'.csv')).write_bytes(('\n'.join(feed)+'\n').encode())
    books={s:load_one(bars/(s+'.csv'))[0] for s in SYMS}
    study.export(books,{},ledger)
    reconcile.base=local
    reconcile.root=ledger
    # Same invented record on both sides tests plumbing only. The other reader is independent on actual records.
    data=(ledger/'Results.json').read_bytes()
    (local/'independent/Results.json').write_bytes(data)
    (local/'independent/Frozen.json').write_text(json.dumps({'sha256':{'Results.json':digest(local/'independent'/'Results.json')}}),encoding='ascii')
    for f in ['Protocol.json','Freeze.json','Source.json','ReviewSeal.json']:
        (local/f).write_text(json.dumps({'sha256':{'ledger/Results.json':digest(ledger/'Results.json')}}),encoding='ascii')
    reconcile.main(local/'review')
    print('Synthetic pipeline check only, no observed prices or independent confirmation.')
