"""Retrospective arithmetic on the already observed exposures. No new signal."""
from pathlib import Path
from math import prod
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from extra import *
PARENT='5df745656129533512e934da7d22a08e77747dd8ff4b7bfdabc94f13afb88a81'
PAIRS=(('trend','breadth'),('passive','trend'),('passive','breadth'))


def analyse(rows, active):
    fixed = {}
    for name, dates in active.items():
        rates=[r['factor'] for r in rows if r['period'] in dates]
        f=prod(rates,start=ONE)
        fixed[name]={'months':len(rates),'factor':f,'end':INITIAL*f,'raw_gain':INITIAL*(f-1)}
    contrasts = {}
    for more,less in PAIRS:
        need(active[less] <= active[more], 'nested exposure')
        only=active[more]-active[less]
        part=[r for r in rows if r['period'] in only]
        f=prod((r['factor'] for r in part),start=ONE)
        keep=fixed[more]['end'] - fixed[less]['end']
        need(fixed[more]['end']==fixed[less]['end']*f,'calendar residual')
        contrasts[more+'_'+less] = dict(longer=more,shorter=less,months=len(part),
            rose=sum(r['factor']>1 for r in part), fell=sum(r['factor']<1 for r in part),
            flat=sum(r['factor']==1 for r in part), gross_factor=f, gross_pct=100*(f-1),
            extra_final=keep, histories=part)
    need(contrasts['passive_trend']['gross_factor']*contrasts['trend_breadth']['gross_factor']
         ==contrasts['passive_breadth']['gross_factor'], 'pair product')
    return dict(fee_free=fixed,comparisons=contrasts)


def verify():
    q=[dict(period='one', factor=F(2)),dict(period='two',factor=F(1,2)),dict(period='three',factor=F(1))]
    sets=dict(passive={'one','two','three'},trend={'one','three'},breadth=set())
    case=analyse(q,sets)
    need(case['fee_free']['passive']['end']==INITIAL,'compounding')
    need(case['comparisons']['trend_breadth']['flat']==1,'flat')
    need(case['comparisons']['passive_trend']['fell']==1,'loss')
    need(case['comparisons']['passive_breadth']['rose']==1,'gain')
    try:
        analyse(q,dict(sets,breadth={'two'}))
    except ValueError:
        return
    raise ValueError('non-nested')


def real():
    checked()
    verify()
    metadata=open_doc(ROOT/'Final.json',PARENT)
    for k,h in metadata['files'].items():
        need(digest((ROOT/k).read_bytes())==h,'original file')
    proof=open_doc(ROOT/'DailyProof.json',PIN)
    original=open_doc(ROOT/'Daily.json',proof['independent']['Daily'])
    raw=(LAB/'multi_asset'/'Adjusted.csv').read_bytes()
    need(digest(raw)==proof['archive'],'historical pin')
    ds,cols=table(raw,proof['as_of'])
    px={d.isoformat():x for d,x in zip(ds,cols['SPY'])}
    held={}
    for strategy in ('breadth','trend','passive'):
        active=[{r['period'] for r in original['months'] if r['strategy']==strategy and
                 r['cost']==fee and r['active']} for fee in FEE]
        need(all(d==active[0] for d in active[1:]),'fees changed months')
        held[strategy]=active[0]
    rows = []
    for step in original['intervals']:
        t=step['period']
        need((t in held['trend'])==step['trend'] and (t in held['breadth'])==(step['trend'] and step['count']>=5)
             and t in held['passive'],'held differs from recorded months')
        a,b=step['start'],step['end']
        if rows:
            need(rows[-1]['end']==a,'non-adjacent months')
        rows.append(dict(period=t,start=a,end=b,factor=px[b]/px[a],signal=step['signal_date'],
                         sector_above=step['count']))
    out=analyse(rows,held)
    need(out['fee_free']['passive']['factor']==px[rows[-1]['end']]/px[rows[0]['start']],'direct passive')
    out.update(original=PARENT,source=proof['archive'],scope='Retrospective, identical exposure decisions, zero fees',
               as_of=proof['as_of'],base=INITIAL,periods=len(rows),code=digest(Path(__file__).read_bytes()))
    return out


def publish():
    result=real()
    blob=encode(result)
    out=HERE/'Comparison.json'
    need(out.resolve()==out,'file path')
    if out.exists():
        need(out.read_bytes()==blob, 'changed output')
    else:
        with out.open('xb') as f:
            f.write(blob)
    print(digest(blob))
    for n,v in result['fee_free'].items():
        print(n,v['months'],words(v['factor']),words(v['end']))
    for pair,data in result['comparisons'].items():
        print(pair,data['months'], data['rose'], data['fell'], data['flat'],
              words(data['gross_factor']),words(data['gross_pct']),words(data['extra_final']))


if __name__=='__main__':
    publish()
