"""Surface only closed reports that match their verified local release candidates."""
from night import DOC,DATA,materials,need
from pathlib import Path
from datetime import datetime,timezone
from hashlib import sha256
import json,re,io,zipfile

HOME=Path(__file__).resolve().parent
AR=HOME.parent
SEALED={'reader':('meter/stage6','Evidence.zip',1,0),
        'shared':('shared/Both','Shared-kit.zip',1,8),
        'price':('field/stage','Checks.zip',12,45),
        'night':('overnight_pairs/stage','Pairs.zip',11,10)}
def value(path):
    need(path.resolve()==path and not path.is_symlink()and path.is_file()and 0<path.stat().st_size<15000000)
    return path.read_bytes()
def payload(data,identifier):
    s=data.decode('utf8');head='<script '
    blocks=[x.split('>',1)for x in s.split(head)[1:]]
    values=[content.split('</script>',1)[0] for attr,content in blocks
            if 'type="application/json"'in attr and ('id="'+identifier+'"')in attr]
    need(len(values)==1)
    return json.loads(values[0])
def extract(name,html,archive):
    if name in DATA:
        obj=payload(html,DATA[name])
        need(not obj.get('fixture')and not obj.get('preview'))
        return obj
    need(name=='night')
    with zipfile.ZipFile(io.BytesIO(archive))as z:
        need(len(z.infolist())<80 and z.namelist().count('Result.json')==1)
        need(z.getinfo('Result.json').file_size<=4000000)
        return json.loads(z.read('Result.json'))
def evidence(site,key,links,stamp):
    src,kit,h,m=SEALED[key]
    href=DOC[key]
    need(href.startswith('../')and not '..'in href[3:])
    folder=site.parent/href[3:]
    need(stamp>=datetime(2026,12,28,h,m,tzinfo=timezone.utc).timestamp())
    for path in (folder,folder.with_name(kit)):
        need(value(path)==value(AR/src/path.name))
    raw=value(folder)
    need(sha256(raw).hexdigest()==links[href])
    return extract(key,raw,value(folder.with_name(kit)))
def show(site,body,stamp):
    cp=body.get('checkpoints')or{}
    if cp.get('index',0)<1:return ''
    found={k for k,s in DOC.items()if s in body['links']}
    if stamp>=1798420888 and 'reader' not in found and 'shared'in found:
        from after_change import after_change
        return after_change(site,{k:evidence(site,k,body['links'],stamp)for k in sorted(found)},cp,stamp)
    if not {'reader','shared'}<=found:return ''
    data={k:evidence(site,k,body['links'],stamp)for k in sorted(found)}
    return materials(data,cp,stamp,body['watchOnly'])
def embed(template,excerpt):
    if not excerpt:return template
    top='<main id="desk" class="wrap">'
    title='<h1>Did the picks beat cash?</h1>'
    need(template.count(top)==template.count(title)==template.count('__STYLE__')==1)
    return (template.replace(top,top+'\n'+excerpt).replace(title,'<h2>Did the picks beat cash?</h2>')
            .replace('__STYLE__','__STYLE__\n'+value(HOME/'night.css').decode('utf8')))
