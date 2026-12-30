"""PIP-295. Read-only HTML and independent receipt audit. No observation collection."""
import sys
from pathlib import Path
from datetime import datetime, timezone
import re, json, base64, hashlib

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
FIELD=LAB/'fieldwork'
TEAM=LAB/'teams'
PUBLIC=LAB.parents[1]/'outputs'/'Pip-Strategies'
sys.path.insert(0,str(HERE))
from common import check, eq, fingerprint, decode, sha, SAFE
import catalog, routes, carry, hindsight

ROUTE='582ea55b23b35fcb8b1abdeecdfc980d771081c6a700f6932b0d270184acc7d2'
SCHEDULE='fe8276df4a68f1e4727ffc3f255cddde5c1a99c96476b25fa0b5a4e537b0c571'
OPENING='cb5e94d77a6d0143a92f2c06aab4a33bf0e265387c17749a677c1eee57e45768'
HOLD='b063f187a7fc01d2276df0a207c7cf07b48164d4eac29bd6c4d89b6018e62c7f'
CEILING='4cc84ebb7aca7a30dcebd8976f92331a81ab019fd8893ad7bee9b32170d16f2d'
SOURCE='https://www.coinlore.com/'

def readonly(event,args):
    if event.startswith(('socket.','subprocess.','os.system','os.spawn','os.remove','os.rename','os.mkdir')):
        raise RuntimeError('offline read-only audit')
    if event=='open' and ((args[1] and any(flag in args[1] for flag in 'wax+')) or (args[2]&3)):
        raise RuntimeError('audit does not write files')
sys.addaudithook(readonly)

def read(path,pin,parse=True):
    check(fingerprint(pin) and path.resolve()==path and path.is_file() and
          path.stat().st_size<=24_000_000,'receipt path or digest')
    data=path.read_bytes()
    check(sha(data)==pin,'pinned bytes differ for '+path.name)
    return decode(data) if parse else data

def safe_values(v):
    if type(v) is int:
        check(abs(v)<=SAFE,'integer outside browser exact range')
    elif isinstance(v,list):
        for x in v: safe_values(x)
    elif isinstance(v,dict):
        for x in v.values(): safe_values(x)

def page(raw,toy,legacy=False):
    text=raw.decode('utf8').replace('\r\n','\n')
    check(text.count('<script')==text.count('</script>')==1,'embedded script')
    script=text.split('<script>')[1].split('</script>')[0]
    csp=base64.b64encode(hashlib.sha256(script.encode('utf8')).digest()).decode()
    check('default-src \'none\'; script-src \'sha256-'+csp+'\'' in text and
          "base-uri 'none'; form-action 'none'" in text,'offline policy')
    check(text.count('href="https:')==1 and
          '<a href="'+SOURCE+'" rel="noopener noreferrer">Data provided by CoinLore</a>' in text,
          'visible catalog attribution')
    check(not re.search(r'\b(?:src|action|href)="(?:http:|//)|<(?:iframe|form|object)\b',text,re.I),
          'unexpected remote or active tag')
    prefix='\n"use strict";\nconst dataset='
    check(script.startswith(prefix),'embedded report')
    body,ui=script[len(prefix):].split(';\n',1)
    data=decode(body)
    safe_values(data)
    eq(data['toy'],toy,'test marker')
    eq('SYNTHETIC FIXTURES ONLY / NO RESEARCH OUTPUT' in text,toy,'synthetic banner')
    eq('TEST ONLY / Pip' in text,toy,'synthetic title')
    ids=re.findall(r'\bid="([^"]+)"',text.split('<script>')[0])
    check(len(ids)==len(set(ids)),'duplicate element')
    responsive='function magnitude(v,places)' in ui
    if responsive:
        check('v!==0 && v<.5*10**(-places)?Math.max(6,Math.ceil(-Math.log10(v))):places' in ui and
              'minimumFractionDigits:dp,maximumFractionDigits:dp' in ui,'tiny signed amounts')
    dollars='magnitude(Math.abs(n)/1e6,dp)' if responsive else '(Math.abs(n)/1e6)'
    cents='magnitude(Math.abs(n)/1e4,3)' if responsive else '(Math.abs(n)/1e4)'
    for fragment in ('const blank="Unknown"',
                     'const dollars=(n,dp=2)=>n==null?blank:(n<0?"−":n>0?"+":"")+"$"+'+dollars,
                     'const pennies=n=>n==null?blank:(n<0?"−":n>0?"+":"")+'+cents,
                     'vs.total/3','vs.without/3','v.peer/3','headline:pennies(z.total)',
                     'row[key]==null||y[key]==null?null:row[key]-y[key]',
                     'diff.amount!=null?dollars(diff.amount):blank','dollars(panels.delta)',
                     'dollars(panels.matched_delta)','dollars(z?.diff)','dollars(z?.perfect)',
                     'dollars(z?.uniform)','dollars(z?.wider)','v?.peer!=null','x.state==="complete"',
                     'q.path?.ending','q.wait.total','q.wsol.total'):
        check(fragment in ui,'missing UI arithmetic or unit mapping: '+fragment)
    if not legacy:
        for fragment in ('balance=h==="1"?q.path?.ending:null','balance!=null && v!=null',
                         'pennies(balance-8000000-v)','p.holds','holdCompare'):
            check(fragment in ui,'hold display')
        check({'holdCard','holdInfo','holdNames','holdCompare'}<=set(ids),'hold elements')
    if not toy:
        check(responsive,'signed zero guard missing')
        eq(ui.strip(),(FIELD/'ui.js').read_text(encoding='utf8').strip(),'rendered review code')
    for key,order in [('period',['1','3s','3']),('branch',['minimum.minimum','expected.expected',
                        'expected.minimum','minimum.expected']),('fee',['standard','base','high','failure']),
                      ('bps',['50','20']),('alt',['core','liquid'])]:
        options=text.split('<select id="'+key+'">')[1].split('</select>')[0]
        eq(re.findall(r'<option value="([^"]+)"',options),order,'defaults '+key)
        if key in ('fee','bps'):
            displayed=re.findall(r'<option value="[^"]+">([^< ]+)',options)
            eq(displayed,['0.62¢','0.062¢','1.24¢','0.93¢'] if key=='fee' else ['0.50%','0.20%'],
               'fee labels '+key)
    return data

def calculate(trade,market,books,ideal,test,source,legacy=False):
    return dict(toy=test,source=source,route=routes.reconstruct(trade,not legacy),
                catalog=catalog.reconstruct(market,test),carry=carry.reconstruct(books,market),
                ceiling=hindsight.reconstruct(ideal,market))

def report(data,stamp):
    q=data['route']['branches'][routes.PRIMARY]
    screens=data['catalog']['screens']
    return dict(html=stamp,synthetic=data['toy'],source=data['source'],
        route_profiles=len(data['route']['branches']),hold_profiles=len(data['route'].get('holds',{})),
        primary=dict(matched=q['matched']['n'],valid=q['valid']['n'],
                     matched_micro=q['matched']['total'],third_micro_vs_trio=q['versus']['total'],
                     ending_micro=q['path'] and q['path']['ending'],verdict=q['verdict']),
        catalog_shared={k:screens[k]['count'] for k in ('core','liquid')},
        account_checks=5*len(data['carry']),
        complete_ceiling_periods=(data['ceiling']['50'] or {}).get('count',0),
        evidence='Static data and script formulas. Browser behavior and source collection are separate checks.')

def receipts(pins):
    check(len(pins)==4 and all(fingerprint(p) for p in pins),'four externally supplied hashes required')
    route_ag,catalog_final,carry_ag,ceiling_end=pins
    reviewer=TEAM/'new_route_review'
    a=read(reviewer/'Final-agreement.json',route_ag)
    check(a['evidence']=='Public indications only' and a['seal']==ROUTE and
          a['checks']['rows']==656 and a['checks']['choice_profiles']==48,'route independent agreement')
    read(reviewer/'agreement.py',a['agreement_code'],False)
    ref=read(reviewer/'Verified-day.json',a['independent'])
    raw=read(LAB/'router_clock'/'Final-22.json',a['operator'])
    read(LAB/'router_clock'/'Final-22.csv',a['csv'],False)
    check(ref['study']=='PIP-211' and ref['seal']==raw['pin']==ROUTE and
          ref['pins']==raw['hashes'] and raw['rows']==a['csv'] and raw['final'] is True,'route source binding')
    z=read(TEAM/'broad_catalog'/'Final.json',catalog_final)
    check(z['schedule']==SCHEDULE and fingerprint(z['head']) and 'CoinLore' in z['attribution'],'catalog source binding')
    repeats=TEAM/'catalog_carry'
    read(repeats/'Seal.json',HOLD,False)
    c=read(repeats/'Receipt.json',carry_ag)
    def account(name):
        return read(repeats/name,c['outputs'][name])
    agreement=account('Agreement.json')
    books=account('Results.json')
    ledger=account('Ledger.json')
    read(repeats/'Report.md',c['outputs']['Report.md'],False)
    for obj in (c,books,ledger,agreement):
        check(obj['head']==z['head'] and obj['seal']==HOLD,'turnover witness')
    for obj in (c,books,ledger):
        check(obj['study']=='PIP-286' and obj['source_final']==catalog_final and
              obj['schedule']==SCHEDULE,'turnover source binding')
    check(agreement['primary']['verdict']==agreement['deletion']['verdict']=='agree'
          and agreement['primary']['accounts']==30 and agreement['adjacent_checks']==33,'turnover agreement')
    books['ledgers']=ledger['ledgers']
    ceiling=TEAM/'broad_ceiling'
    read(ceiling/'Seal.json',CEILING,False)
    d=read(ceiling/'Evidence.json',ceiling_end)
    eq(d['provenance'],dict(seal=CEILING,head=z['head'],final=catalog_final,opening=OPENING,
                             schedule=SCHEDULE),'perfect ranking source binding')
    check(d['study']=='PIP-290','ceiling source')
    return ref,z,books,d

def destination(stage,stamp,provided=None):
    check(stage in ('preview','final') and fingerprint(stamp),'HTML stage and full digest')
    folder,name=(FIELD,'Draft-'+stamp[:12]+'.html') if stage=='preview' else (PUBLIC,'Fieldwork.html')
    expected=folder/name
    if provided is not None:
        requested=Path(provided).absolute()
        check(requested.parent==folder and requested.name==name,'exact rendered filename and folder required')
    return expected

def final(args,stage):
    check(len(args) in (5,6),'preview or final HTML_SHA [PATH] ROUTE_AGREEMENT CATALOG_FINAL CARRY_RECEIPT CEILING_EVIDENCE')
    check(datetime.now(timezone.utc)>=datetime(2026,12,29,22,41,tzinfo=timezone.utc),
          'final review is not open')
    stamp=args[0]
    requested=destination(stage,stamp,args[1] if len(args)==6 else None)
    pins=args[-4:]
    actual=page(read(requested,stamp,False),False)
    eq(actual['source'],pins,'four report inputs')
    wanted=calculate(*receipts(pins),False,pins)
    eq(actual,wanted,'report')
    return dict(stage=stage,**report(actual,stamp))

if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
          and sys.dont_write_bytecode and __debug__,'Python 3.12 -B -I -S')
    if sys.argv[1:]==['fixtures']:
        import examples
        result=examples.run(sys.modules[__name__])
    elif sys.argv[1:2] in (['preview'],['final']):
        result=final(sys.argv[2:],sys.argv[1])
    else:
        raise SystemExit('Use fixtures, or preview|final HTML_SHA [PATH] ROUTE_AGREEMENT CATALOG_FINAL CARRY_RECEIPT CEILING_EVIDENCE')
    print(json.dumps(result,sort_keys=True,indent=2))

