"""Reproduce order and membership only. No prices are retained or compared."""
from hashlib import sha256
from pathlib import Path
import json


BASE = Path(__file__).resolve().parents[3]
SHARES = {'Common Stock','Class A Common Stock','Ordinary Shares','Class A Ordinary Shares',
          'American Depositary Shares'}
OTHER = {'Warrant','Warrants','Rights','Contingent Value Rights'}


def _read(path,expected):
    raw=path.read_bytes()
    if sha256(raw).hexdigest()!=expected:
        raise ValueError('changed_input')
    return raw


def _lookup(rows,classes,flags):
    if len(rows)!=len(set(rows)):
        raise ValueError('duplicate_symbol')
    kept=[s for s in rows if classes.get(s) in SHARES]
    return dict(first_five=kept[:5],raw_positions=[rows.index(s)+1 for s in kept[:5]],
                remaining_shares=kept[5:],normal_only=[s for s in kept if flags[s]=='N'],
                deficient=[s for s in kept if flags[s]=='D'],
                held_without_exact_name=[s for s in rows if s not in classes])


def check():
    early=json.loads(_read(BASE/'dataset/mover_types/Screen.json',
        'edf94d7d76a142ebd7ddbcb308a1b52b40304b9edd62da4916da6ed1fff17452'))
    late=json.loads(_read(BASE/'operator/paper/AppMovers.json',
        '31d8a9d24bd351d5cc6d6b9ea41fba62fdf2a271b0b54bc381a51fe5f31b7747'),
        object_hook=lambda row:row.get('symbol',row))
    directory=_read(BASE.parent/'world33/dataset/first/inputs/nasdaq.txt',
        '8a5f9fe98c6ec5f78ca99d127f34d9df4041474c6ab9c6704ad9129d9c315948')
    sides=('gainers','losers')
    needed=set(early['gainers']+early['losers']+late['gainers']+late['losers'])
    classes,flags={},{}
    for line in directory.decode().splitlines()[1:-1]:
        s,name,_,test,status,_,etf,ns=line.split('|')
        if s not in needed:
            continue
        kind=name.rsplit(' - ',1)[-1]
        if s in classes or test+etf+ns!='NNN' or kind not in SHARES|OTHER or status not in ('D','N'):
            raise ValueError('unexpected_security')
        classes[s],flags[s]=kind,status
    if needed-classes.keys()!={'FLYX.WS','CLBR.WS','NE.WS'}:
        raise ValueError('unmatched_symbols')
    report=dict(early=early['screen_utc'],late=late['asof_utc'],requested=late['requested_per_side'])
    expected=(['DFLI','CYCU','NWGL','JLHL','INTZ'],['LXEH','WXM','LNKS','JEM','FFAI'])
    for side,wanted in zip(sides,expected):
        a,b=early[side],late[side]
        old,new=(_lookup(rows,classes,flags) for rows in (a,b))
        if new['first_five']!=wanted or len(new['normal_only'])!=4:
            raise ValueError('prefix_changed')
        report[side]=dict(retained=len(b),in_both=len(set(a)&set(b)),prior_five=old['first_five'],
            added=[s for s in b if s not in a],left=[s for s in a if s not in b],
            **new)
    if any(set(src['gainers'])&set(src['losers']) for src in (early,late)):
        raise ValueError('overlap')
    return report
