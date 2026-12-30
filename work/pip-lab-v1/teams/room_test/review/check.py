"""Post-score cross-check of the independent reproduction. Does not change the screen."""
from collections import Counter,defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from statistics import median
from struct import unpack_from
import json
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import replay as r

EXPECTED={
    'Seal.json':'6c3b33ccab94553daa06c93618d03ad0a48d5d1aeafbfefa8e474d089aee8aaa',
    'Masks.json':'5615513486cb806ddd1eb9f517860edf58dc540d00c1dcffcc7572d9a47313ae',
    'Coverage.json':'92a4fb74a37634f13fe8838b88c0d2be6eabb704e2e943ca9647ac789abd2b09',
    'Totals.json':'c53252ca80d33f4365d14f1187a9eb9f3409f980cfed4af60aa2ea4a7acd0254'}


def direct(grid,symbol,stamp,days,stake):
    if stake!=620000:
        return 'undersized'
    last=(stamp-grid.begin)//3600-1
    oldest=last-7*days
    if oldest<0 or last>=grid.length:
        return 'unavailable'
    j=grid.names.index(symbol)
    anchors=[]
    for t in range(last,oldest-1,-1):
        vals=unpack_from('<ddddddd',grid.blob,56*(j*grid.length+t))
        if min(vals[:6])<=0:
            return 'unavailable'
        if (last-t)%days==0:
            anchors.append(Fraction(Decimal(repr(vals[0]))))
    changes=[abs(end/opened-1) for end,opened in zip(anchors[:-1],anchors[1:],strict=True)]
    m=median(changes)
    gross=int(620000*(1+m)*Fraction(998,1000)**2)
    return 'retained' if gross-620000-6200>0 else 'below'


def independently_check(account,out,decisions):
    hours,grid,standard,higher=account
    admitted=[]
    groups=defaultdict(list)
    seen=[]
    for event in standard['trades']:
        d,name,_,_,_,size,_,value,_=event
        label=direct(grid,name,d,hours,size)
        seen.append(label)
        if label=='retained':
            admitted.append(event)
        if label in ('retained','below'):
            groups[(name,datetime.fromtimestamp(d,timezone.utc).strftime('%Y%m'))].append(
                (label=='retained',value))
    gap=standard['unresolved']
    if gap:
        seen.append(direct(grid,gap['asset'],gap['decision'],hours,gap['size']))
    assert seen==decisions
    assert len(admitted)==out['retained']
    assert out['kept_negative']==sum(x[7]<0 for x in admitted)
    assert out['skipped_negative']==sum(x[7]<0 for x in standard['trades'])-out['kept_negative']
    control=Fraction(0)
    mixed=0
    for cell in groups.values():
        n=sum(keep for keep,_ in cell)
        control+=Fraction(n*sum(pnl for _,pnl in cell),len(cell))
        mixed+=0<n<len(cell)
    assert (len(groups),mixed)==(out['groups'],out['mixed'])
    stress={tuple(t[:6]):t[7] for t in higher['trades']}
    unmatched=[e for e in admitted if tuple(e[:6]) not in stress]
    assert len(unmatched)==out['stress_unmatched']
    if gap:
        assert all(out[f] is None for f in ('net','original','usable_net','stress','without_best','random','unstratified'))
        return
    assert out['net']==sum(t[7] for t in admitted)
    assert out['without_best']==out['net']-max([0]+[t[7] for t in admitted])
    assert Fraction(*out['random'])==control
    if not mixed:
        assert out['net']==control
    usable=[x for cell in groups.values() for x in cell]
    assert out['usable_net']==sum(pnl for _,pnl in usable)
    assert Fraction(*out['unstratified'])==Fraction(out['usable_net']*len(admitted),len(usable) or 1)
    if unmatched:
        assert out['stress'] is None
    else:
        assert out['stress']==sum(stress[tuple(e[:6])] for e in admitted)


def totals(values):
    known=[v for v in values if v['net'] is not None]
    assert all(v['affordable'] for v in known)
    return dict(total=len(values),known=len(known),unresolved=sum(v['unresolved'] for v in values),
        all_closed_prefixes={key:sum(v[key] for v in values) for key in
            ('original_sales','retained','unavailable','below','undersized','stress_unmatched')},
        resolved_only={key:sum(v[key] for v in known) for key in (
            'original_sales','retained','unavailable','below','undersized','kept_negative',
            'skipped_negative','stress_unmatched','groups','mixed','all_kept','all_skipped')},
        no_mixed=sum(v['mixed']==0 for v in known),retained100=sum(v['retained_100']for v in known),
        max_retained=max((v['retained'] for v in known),default=None),
        idle=sum(v['retained']==0 for v in known),improved=sum(v['net']>v['original']for v in known),
        cash=sum(v['net']>0 for v in known),sol=sum(v['net']>v['hold_sol']for v in known),
        above_usable=sum(v['net']>v['usable_net']for v in known),
        above_matched=sum(v['net']>Fraction(*v['random'])for v in known),
        tie_matched=sum(v['net']==Fraction(*v['random'])for v in known),
        above_unstratified=sum(v['net']>Fraction(*v['unstratified'])for v in known),
        positive_without_best=sum(v['without_best']>0 for v in known),
        missing_stress=sum(v['stress'] is None for v in known),
        positive_stress=sum(v['stress'] is not None and v['stress']>0 for v in known),
        passed_period=sum(v['eligible'] for v in known))


if __name__=='__main__':
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert sys.version_info[:2]==(3,12)
    files={k:r.parsed(HERE/k,want) for k,want in EXPECTED.items()}
    for name,want in files['Seal.json'].items():
        r.file(HERE/name,want)
    paths=r.inputs()
    rows=files['Totals.json']
    masks=files['Masks.json']
    assert paths.keys()==rows.keys()==masks.keys()==files['Coverage.json'].keys()
    for key,data in paths.items():
        assert files['Coverage.json'][key].items()<=rows[key].items()
        independently_check(data,rows[key],masks[key])
    report={'source_hashes':EXPECTED,'check_sha256':r.checksum(Path(__file__)),
            'decisions_checked':sum(map(len,masks.values())),
            'both_periods':[k.removesuffix('/later') for k,v in rows.items() if k.endswith('/later')
                         and v['eligible'] and rows[k.removesuffix('/later')+'/validation']['eligible']]}
    for b in ('majors','solana','all'):
        for phase in ('validation','later'):
            subset=[v for k,v in rows.items() if k.endswith(phase) and (b=='all' or k.startswith(b+'/'))]
            report[b+'/'+phase]=totals(subset)
    print('verification',r.write_once('Verification.json',report))
