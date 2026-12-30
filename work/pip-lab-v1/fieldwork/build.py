"""PIP-295 | Private, offline display of reconciled studies. Synthetic builds cannot publish."""
from pathlib import Path
import sys, json, re
D=Path(__file__).resolve().parent
L=D.parent
sys.path[:0]=[str(D),str(L/'explore'),str(L/'ops')]
import summary
from package import Report,need,sha,packed,save,loaded
def offline(event,args):
    if event.startswith(('socket.', 'subprocess.', 'os.system')):
        raise RuntimeError('offline only')
sys.addaudithook(offline)

AR='582ea55b23b35fcb8b1abdeecdfc980d771081c6a700f6932b0d270184acc7d2'
AC='fe8276df4a68f1e4727ffc3f255cddde5c1a99c96476b25fa0b5a4e537b0c571'
FIRST='cb5e94d77a6d0143a92f2c06aab4a33bf0e265387c17749a677c1eee57e45768'
SR='b063f187a7fc01d2276df0a207c7cf07b48164d4eac29bd6c4d89b6018e62c7f'
SC='4cc84ebb7aca7a30dcebd8976f92331a81ab019fd8893ad7bee9b32170d16f2d'
READER='teams/new_route_review/'
CAT='teams/broad_catalog/'
CARRY='teams/catalog_carry/'
CEIL='teams/broad_ceiling/'

class Display(Report):
    def render(self,at):
        b,meta=super().render(at)
        # One static, visible reference. The browser makes no request on load.
        import os
        example=(L/CAT/'README.md').resolve()
        local=os.path.relpath(example,at).replace(os.sep,'/')
        target='https://www.coinlore.com/'
        marker=f'<a href="{local}">Data provided by CoinLore</a>'.encode()
        need(b.count(marker)==1,'credit')
        with_credit=b.replace(marker,f'<a href="{target}" rel="noopener noreferrer">Data provided by CoinLore</a>'.encode())
        need(with_credit.count(b'href="https:')==1,'one citation')
        meta['external_reference']=target
        meta['links'].remove(example.relative_to(L.parents[1]).as_posix())
        return with_credit,meta

def bind(report,pins):
    # Never consume provisional runs in a final display.
    import read_window as w
    report.read('ops/read_window.py')
    report.read(D/'Plan.md')
    report.read(D/'summary.py')
    a,g,h,j=pins
    _,hours,head,states,halt=w.history('route')
    need('pending' not in states and len(hours)==22 and w.R0==AR,'route clocks')
    ag=report.obj(READER+'Final-agreement.json',a)
    need(ag['evidence']=='Public indications only' and ag['seal']==AR and
         ag['checks']['rows']==656 and ag['checks']['choice_profiles']==48,'route audit')
    p=report.obj('router_clock/Final-22.json',ag['operator'])
    report.read('router_clock/Final-22.csv',ag['csv'])
    report.read(READER+'Verified-day.json',ag['independent'])
    report.read(READER+'agreement.py',ag['agreement_code'])
    need(p['hashes']==hours and p['pin']==AR and p['rows']==ag['csv'] and p['halted']==halt,'route chain')
    _,files,head,states,halt=w.history('broad')
    need('pending' not in states and len(files)==12 and files[0]==FIRST and w.B0==AC,'catalog clocks')
    b=report.obj(CAT+'Final.json',g)
    need(b['head']==head and b['schedule']==AC and 'CoinLore' in b['attribution'] and bool(b['halt'])==halt,'catalog chain')
    c=report.obj(CARRY+'Receipt.json',h)
    need(c['seal']==SR and c['head']==head and c['source_final']==g and c['schedule']==AC,'carry chain')
    report.read(CARRY+'Seal.json',SR)
    for name in ('Ledger.json','Agreement.json','Report.md'):
        report.read(CARRY+name,c['outputs'][name])
    z=report.obj(CARRY+'Results.json',c['outputs']['Results.json'])
    need(z['source_final']==g and z['head']==head and z['seal']==SR,'cost comparison')
    report.read(CEIL+'Seal.json',SC)
    d=report.obj(CEIL+'Evidence.json',j)
    need(d['provenance']==dict(seal=SC,head=head,final=g,opening=FIRST,schedule=AC) and
         d['evidence']['independent_agreement'] is True,'breadth comparison')
    return dict(toy=False,source=pins,route=summary.routes(p),catalog=summary.broad(b),
                carry=summary.carry(z),ceiling=summary.ceiling(d))

def run(argv):
    need(sys.version_info[:2]==(3,12) and sys.flags.dont_write_bytecode and sys.flags.isolated
          and sys.flags.no_site and __debug__,'Python 3.12 -B -I -S required')
    if len(argv)==2 and argv[0]=='fixtures':
        import mock
        example=argv[1]
        data=mock.fixtures(example)
        need(data['toy'] is True,'synthetic')
        r=Display(D,'Fieldwork',lambda p:data)
        u,m=r.render(D)
        u=u.replace(b'<body>',b'<body><strong style="color:#fff;background:#521d3b;padding:12px;display:block">SYNTHETIC FIXTURES ONLY / NO RESEARCH OUTPUT</strong>')
        u=u.replace(b'<title>Pip',b'<title>TEST ONLY / Pip')
        save(D/('Draft-'+sha(u)[:12]+'.html'),u)
        print('Synthetic',example,sha(u))
        return
    need(len(argv) in (5,7) and argv[0] in ('preview','release','check')
         and all(re.fullmatch('[a-f0-9]{64}',x) for x in argv[1:]),'action and four final evidence hashes')
    p=Display(D,'Fieldwork',lambda report:bind(report,argv[1:5]))
    p.run([argv[0]]+argv[5:])

if __name__=='__main__':
    run(sys.argv[1:])
