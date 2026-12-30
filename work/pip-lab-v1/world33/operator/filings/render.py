"""Assemble a local searchable reference from the four verified snapshots."""
from pathlib import Path
import json,sys,hashlib,base64,re
H=Path(__file__).resolve().parent
def render():
    data=(H/'Shares.json').read_bytes()
    if hashlib.sha256(data).hexdigest()!='75d83f647ea27f4b220d0a22d0a4830632ad416ba4660322c74ac3ec6f5dba4f':
        raise ValueError('unreviewed holding packet')
    d=json.loads(data)
    need=d['summary']
    if [len(d['rows']),need['records'],need['identifier_country_conflicts'],need['by_country']['IL'],need['by_country']['US']]!=[9815,12037,205,129,1615]:
        raise ValueError('review the totals')
    if any(not re.fullmatch(r'https://www\.sec\.gov/Archives/edgar/data/\d+/\d+/primary_doc\.xml',c['link'])for c in d['funds'].values()):
        raise ValueError('unsafe link')
    tmpl=(H/'page.html.in').read_text(encoding='utf8')
    js=(H/'page.js').read_text(encoding='utf8')
    hashcode=base64.b64encode(hashlib.sha256(js.encode('utf8')).digest()).decode()
    safe=data.decode('ascii').replace('&',r'\u0026').replace('<',r'\u003C').replace('>',r'\u003E')
    for token,t in [('@HASH@',hashcode),('@CODE@',js),('@DATA@',safe)]:
        if tmpl.count(token)!=1:raise ValueError('placeholder')
        tmpl=tmpl.replace(token,t)
    if tmpl.count('</script>')!=2 or re.search(r'<(?:form|iframe|embed|img)\b| src=|innerHTML|import\(|fetch\(',tmpl,re.I):
        raise ValueError('unexpected access')
    return tmpl.encode('utf8')
if __name__=='__main__':
    b=render()
    dst=H/'Holdings.html'
    if sys.argv[1:]==['seal']:
        with dst.open('xb')as f:f.write(b)
    if dst.read_bytes()!=b:raise ValueError('wrong output')
    print(len(b),hashlib.sha256(b).hexdigest())
