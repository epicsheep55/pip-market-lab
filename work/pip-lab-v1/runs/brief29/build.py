"""Prepare a local, offline explanation from independently checked aggregates."""
from decimal import Decimal as D
import runpy,json,hashlib,sys,re,os
from pathlib import Path
HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
OUT=LAB.parents[1]/'outputs'/'Pip-Strategies'
def digest(b):return hashlib.sha256(b).hexdigest()
def data():
    saved=(HERE/'Explained.json').read_bytes()
    assert digest(saved)=='a23e7d39aee98dfdbb47086552359d09542ca157e08485cfea97e596d6fe568e'
    assert digest((HERE/'ReviewCounts.json').read_bytes())=='ea137404df1c32e2cf17c84004a163a6650b4d7412325fc72f811f9b6ade2bf2'
    proof=json.loads(saved)
    assert runpy.run_path(str(HERE/'explain.py'))['verify']()==proof
    assert proof['matched_exits']==266 and proof['different_units']==115
    answer={}
    def cents(value):
        return ('+' if value>=0 else '−')+format(abs(value)*100,'.2f')+'¢'
    for k in ['10','40']:
        r=proof['paths'][k]
        offset=D(k)/10000
        answer[k]={'buy':'$'+format(1+offset,'.3f'),'sell':'$'+format(1-offset,'.3f'),
                   'gross':cents(D(r['gross'])),'fee':cents(-D(r['fees'])),
                   'slip':cents(-D(r['adverse_and_ticks'])),'net':cents(D(r['net'])),
                   'end':'$'+format(D(r['finish']),'.2f')}
    return answer
def render(where,rows):
    rel=lambda p:Path(os.path.relpath(p,where)).as_posix()
    s=(HERE/'page.html').read_text(encoding='utf8')
    s=s.replace('@@CSS@@',(HERE/'page.css').read_text(encoding='utf8')).replace('@@LAB@@',rel(LAB)).replace('@@OUT@@',rel(OUT))
    s=s.replace('@@DATA@@',json.dumps(rows,separators=(',',':'),ensure_ascii=False))
    assert '@@' not in s and 'http' not in s.replace('http-equiv','')
    links=re.findall('href="([^"]+)"',s)
    assert len(links)==3
    assert all((where/k).resolve().is_file() and (where/k).resolve().is_relative_to(LAB.parents[1]) for k in links)
    return s.encode()
def save(path,b):
    assert path.parent==path.resolve().parent and not path.is_symlink()
    if not path.exists():
        with path.open('xb') as f:f.write(b)
    assert path.read_bytes()==b
if __name__=='__main__':
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.dont_write_bytecode and sys.flags.no_site and sys.flags.isolated
    mode,*pins=sys.argv[1:]
    assert mode in ('draft','publish','check')
    rows=data()
    first=render(HERE,rows)
    last=render(OUT,rows)
    targets=[HERE/('Draft-'+digest(first)[:12]+'.html'),HERE/('Delivery-'+digest(last)[:12]+'.html')]
    if mode!='draft':assert pins==[digest(first),digest(last)]
    for path,raw in zip(targets,[first,last]):
        if mode=='draft':save(path,raw)
        assert path.read_bytes()==raw
        print(path.stem,digest(raw))
    if mode!='draft':
        final=OUT/'MorningDec.html'
        if mode=='publish':save(final,last)
        assert final.read_bytes()==last
        print(final.name,'verified')
    print(rows)
