"""PIP-417. Read only saved releases and their linked evidence. Never run either page."""
import hashlib
import json
from pathlib import Path
import posixpath

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
LAB = 'work/pip-lab-v1/progress50/'
PAGES = 'outputs/Pip-Strategies/'
ARCHIVE = LAB + 'evidence/round57/archive/'
PIN = {
    'Roadmap': '648852dd22d3b25ebfc9d33c4d6da84d62b25322daaa54a60e539ff2eb3e9b7f',
    'ScanReview': '3fdf098623d9ddf641ecac7f0352efc0eb49a903f0442e688e7adabeaddcae28',
    'Growth': 'e25d267a754d333a636f6a99af625cdac6f25e29a671bab18812008472bd7c73',
}
ROAD = LAB + 'steps/Proof-648852dd22d3.json'
SCAN = LAB + 'steps/grouping/Source-3fdf098623d9.json'
PINS = {
    ROAD: '83f63af6f49b6f22b0089b1ab9ae30af3d0b9838f620f701d3aa3b77988c95b7',
    SCAN: 'c477369e069b26bcced1bfcc00747f708db0007c01832ec2259b5b0a5d9c6a66',
    LAB+'steps/QA-648852dd22d3-installed.json': '47608b4c47b8016f27c43b2a1d116225531eba32a5b0eb051523326ef34e40c9',
    LAB+'steps/grouping/QA-3fdf098623d9-installed.json': '44b576dbfeab3da6db8201c0d0ed30933b71cfb3ae40b92d73b6b798cd43b1ee',
    **{ARCHIVE+k+'.txt': v for k,v in PIN.items()},
}
def require(flag, message):
    if not flag:
        raise ValueError(message)

def read(key, digest):
    require(key.startswith(LAB) and '..' not in key and '\\' not in key and ':' not in key
            and '/amounts/' not in key and '/round56/' not in key and not key.endswith('/Rows.json'), key)
    raw = (ROOT/key).read_bytes()
    require(hashlib.sha256(raw).hexdigest()==digest, 'source changed '+key)
    return raw

def unique(items):
    values = dict(items)
    require(len(values)==len(items), 'duplicate key')
    return values

def js(page, name):
    tag = 'const '+name+'='
    require(page.count(tag)==1, name)
    left, rest = page.split(tag)
    obj, end = json.JSONDecoder(object_pairs_hook=unique).raw_decode(rest)
    return obj, (left, rest[end:])

def manifest():
    a,b = (json.loads(read(k,PINS[k])) for k in (ROAD,SCAN))
    require(a['page']==PIN['Roadmap'] and b['page']==PIN['ScanReview']
            and b['live_authority'] is False and b['orders']==0, 'page receipt')
    pins = dict(PINS)
    for key, value in [*a['source'].items(), *b['sources'].items()]:
        if key.startswith(PAGES):
            require(key in {PAGES+k+'.html' for k in PIN} and PIN[Path(key).stem]==value, key)
            continue
        require(pins.setdefault(key,value)==value,'pin conflict '+key)
    pins[LAB+'steps/Draft-d2036c8d5f0a.html']=a['preview']
    require(pins[LAB+'steps/grouping/Draft-a0c94d35eb1d.html']==b['draft'],'scan draft')
    require(pins[LAB+'steps/Previous-38504e8bc032.txt']==a['prior'],'prior')
    return pins

def installed(page,draft,token,directory):
    """Only relative href values may differ when a draft moves to the published path."""
    new,nshape=js(page,token)
    old,oshape=js(draft,token)
    require(nshape==oshape,'script or markup changed')
    def normalized(obj,base):
        return dict(obj,links={k:posixpath.normpath(posixpath.join(base,v)) for k,v in obj['links'].items()})
    actual = normalized(new,PAGES)
    require(json.dumps(actual,sort_keys=True)==json.dumps(normalized(old,directory),sort_keys=True),
            'payload changed')
    return new, set(actual['links'].values())

def milestones(road, scan, prior, progress, saved, agreement, later):
    steps=road['steps']
    marks=[[s['gone'],s['n']] if 'n' in s else None for s in steps]
    require(marks==later['steps']==[[1,4],[0,1],[0,1],[0,100],[0,4],None], 'credit')
    for k in ('title','who','measure','n','gone','near'):
        require([s.get(k) for s in prior['steps']]==[s.get(k) for s in steps], k)
    require([(i,j) for i,s in enumerate(steps) for j,t in enumerate(s['todo']) if t[0]=='done']==[(0,0)],
            'extra completion')
    require(road['funnel']==progress and progress['diagnostic_only'] is True and
            progress['market']=={'done':1,'total':4} and progress['paper']=={'done':0,'total':100},
            'earlier window')
    require(scan['observed']['fictional'] is False and scan['example']['fictional'] is True and
            scan['observed']['model']==saved['model'],'sample provenance')
    q=agreement['qualification']
    require(agreement['authority'] is False and agreement['official_credit']==agreement['orders']==0
            and q['live_authority'] is False and q['verified_trades']==q['official_credit']==0
            and q['qualified']==[] and q['first'] is None and q['all']['usable']==q['all']['both_risk']==0
            and later['step_credit']==later['verified_trades']==0 and later['live_authority'] is False,
            'invalid qualification')
    require(road['shifted']==later['sequence'] and road['failures']==later['additional_failures'],'overlay')
    return marks

def proof(roadmap_html,scan_html):
    pins = manifest()
    used = dict(PINS)
    def take(key):
        used[key]=pins[key]
        return read(key,pins[key])
    def data(key):
        return json.loads(take(LAB+key))
    for name in PINS:
        take(name)
    road,rd=installed(roadmap_html,take(LAB+'steps/Draft-d2036c8d5f0a.html').decode(),
                      'model', LAB+'steps')
    scan,sd=installed(scan_html,take(LAB+'steps/grouping/Draft-a0c94d35eb1d.html').decode(),
                      'packet', LAB+'steps/grouping')
    destinations=rd|sd
    navigation=destinations-({PAGES+k+'.html' for k in PIN}|set(pins))
    require(navigation=={'PLAN.md','TASKS.md'} and all((ROOT/key).is_file() for key in navigation),
            'navigation names')
    for key in sorted(destinations-navigation):
        take(ARCHIVE+Path(key).stem+'.txt' if key.startswith(PAGES) else key)
    previous=js(take(LAB+'steps/Previous-38504e8bc032.txt').decode(),'model')[0]
    require({k for k in set(road)|set(previous) if road.get(k)!=previous.get(k)}
            =={'lead','steps','reserved','failures','peer','shifted','links'}, 'unexpected study change')
    require(scan['observed']==data('steps/grouping/Example.json') and
            scan['example']==data('evidence/round49/syntheticExample.json'),'wrong source label')
    marks=milestones(road,scan,data('steps/Next.json'),data('evidence/round43/Progress.json'),
                     data('evidence/round52/Result.json'),data('steps/grouping/Agreement.json'),
                     data('ops/Fourteenth.json'))
    for phrase in ["get('track').hidden=!s.n", "const pc=100*s.gone/s.n", "get('bar').value=pc",
                   "No rule qualifies yet", "No full example yet", "selectStep(0,false)",
                   "This page cannot authorize or place a trade.", "All 96 sales"]:
        require(phrase in roadmap_html, phrase)
    for phrase in ["$('disclaimer').hidden=!fictional", "active=(fictional?packet.example:packet.observed).model",
                   "No order can be placed from this page."]:
        require(phrase in scan_html,phrase)
    return dict(result=dict(steps=marks, page_sha256=PIN, progress_pct=[25,0,0,0,0,None],
                    unique_targets=len(destinations), pinned_targets=len(destinations-navigation),
                    mutable_navigation=sorted(navigation), credit_added=0, verified_trades=0,
                    live_authority=False, draft_differences='Only relative link paths changed.'),
                issues=[], used=used)
