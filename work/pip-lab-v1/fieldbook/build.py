"""Single-file viewer, no server. Preserve previously published editions."""
from series import *
import base64,os,tempfile,urllib.parse
from pathlib import PurePosixPath
FONT=LAB.parent/'pip-marks/dashboard/web'
PINS=dict(edge='4ea97698754fd7d98238aee48c5e62c4cb8519c07323b824503089798b257b61',
          aligned='e1c6131dd5602b857339dc136786911ddfb0dac0c3d921aa9eddb2bd3b143f3c',
          visits='44630ae1539bac431bf395dc45a9111ef59cdc0df5d055e88014216af891814d',
          return_path='b613c9bf82db783e38825038e8ef40b7cabac04609a8276fcc260023704165fd')
def vet(names):
    a=load(TEAM/'hold_extension/handoff.json','a1864085123ee0b6e42ef241075d459a905a664fda1b07599ea2a36827aba81a')
    b=load(TEAM/'extension_history/results/Receipt.json','185ec6266b995da4db04cdbf397831c7c925772f03ae6421a9c203fffead6355')
    for f in ('cases','trades','comparisons','passive'):
        get(TEAM/'hold_extension'/(f+'.csv'),a['files'][f+'.csv'])
        get(TEAM/'extension_history/results'/(f+'.csv'),b['sealed']['files'][f]['sha256'])
    for n,h in PINS.items():
        get(LAB/n/('Code.json' if n=='return_path'else'Design.json'),h)
    get(TEAM/'exit_costs/grid.json','a3aee968c7a493e249a9373e2e330226474e4f6042bfdc45c213b6475f358842')
    if 'transfer'in names:
        manifest=load(LAB/'sectors/Results.json','9f0b3d9ac556962738c7400866c9a8fea38fdfd776a0510f34cd4a9da77d0011')
        main=TEAM/'extension_transfer/results'
        receipt=load(main/'receipt.json',manifest['scoring'])['sealed']
        require(receipt['code']=='924b63c4849c1ceb621c3d48fdab1451bd04a47fcfd4aae7aff8cee4ace46037')
        for k in ('cases.csv','trades.csv','passive.csv','comparisons.csv'):
            get(main/k,receipt['output'][k]['sha256'])
def observations(n):
    ary=[]
    for k in range(n):
        f=LAB/'visits'/f'window-{k}.json'
        data=load(f)
        require(data['pin']==PINS['visits'])
        x=data['summary'];allrows=x['all'];hist=allrows['histogram']
        require(sum(hist)==allrows['rows']and len(hist)==13 and sum(hist[10:])>=allrows['actual_pattern']>=allrows['stored_approvals'])
        require(len(allrows['negative'])==12 and sum(allrows['negative'].values())==sum((12-i)*q for i,q in enumerate(hist)))
        if k:
            v=load(LAB/'return_path'/f'block-{k}.json')
            require(v['source']==sha(get(f))and v['pin']==PINS['return_path']and v['period']==k)
            x['follow']=v['out']['focus']
        ary.append(x)
    return ary
def future(n):
    result=[]
    for k in range(n):
        f=LAB/'edge'/f'block-{k}.json'
        origin=load(f)
        v=load(LAB/'aligned'/f'block-{k}.json')
        x=origin['summary'];y=v['counts']
        require(v['key']==k==origin['block']and origin['pin']==PINS['edge']and v['pin']==PINS['aligned']and v['parent']==sha(get(f)))
        require(x['start']==1798416000+k*7200 and x['end']==x['start']+7200)
        for name in ('primary','secondary'):
            z=y['paired'][name]
            require(z['won']<=z['aligned']<=z['complete']==x['paired'][name]['priced'])
        result.append(dict(a=x,b=y,label=utc(x['start'])+' – '+utc(x['end'])[-5:]))
    return result
def links(names):
    def lab(path):return '../../work/pip-lab-v1/'+path
    entries=[('../Pip-Workbench/Start.html','Previous research desk'),('manrope-LICENSE.txt','Manrope font license'),
        (lab('teams/hold_extension/README.md'),'When to keep holding'),(lab('teams/hold_extension/review/README.md'),'Independent check'),
        (lab('teams/extension_history/README.md'),'Older markets'),(lab('teams/gap_review/README.md'),'Gaps in the price history'),
        (lab('teams/resumption/README.md'),'Separate reopening example'),(lab('teams/exit_costs/README.md'),'Full and partial sales'),
        (lab('teams/exit_costs/Full-sale.csv'),'All 48 cost cases'),(lab('teams/refund_test/README.md'),'Why a deposit can stay locked'),
        (lab('teams/review_reasons/README.md'),'What ten votes mean'),(lab('visits/Plan.md'),'How reviews were counted'),
        (lab('return_path/Plan.md'),'Revisit windows'),(lab('edge/Plan.md'),'Rules for comparing later marks'),
        (lab('aligned/Plan.md'),'Timing and missing prices')]
    if 'transfer'in names:
        entries[4:4]=[(lab('teams/extension_transfer/README.md'),'The two ranked groups'),(lab('sectors/Sources.md'),'Source selection'),(lab('sectors/Results.json'),'Data and result checks')]
    for url,label in entries:
        require(re.fullmatch(r'[a-zA-Z0-9./_-]+',url)and label)
        if url!='manrope-LICENSE.txt':get((DEST/url).resolve())
    return entries
def html(data):
    layout=get(FOLDER/'Home.html')
    css=get(FOLDER/'main.css')
    scripts=b'\n'.join(get(FOLDER/n)for n in ('holds.js','details.js'))
    font=get(FONT/'manrope.woff2','8c2def024c1bf31aacf3624ae3c4d701269b4ec3dc765c04830839f0d36b2d9e')
    css=css.replace(b'@FONT@',base64.b64encode(font))
    payload=dump(data).replace(b'<',b'\\u003c').replace(b'>',b'\\u003e').replace(b'&',b'\\u0026')
    for key,b in [(b'@CSS@',css),(b'@JS@',scripts),(b'@DATA@',payload)]:
        require(layout.count(key)==1)
        layout=layout.replace(key,b)
    require(layout.count(b'<script')==layout.count(b'</script>')==2)
    return layout
def files(release,count,n):
    names=list(STUDIES)if release else ['original','previous']
    vet(names)
    groups=[g for name in names for g in groupdata(name)]
    grid=scenarios()
    windows=observations(count)
    prices=future(n)
    end=windows[-1]['end']
    if prices:end=max(end,prices[-1]['a']['end'])
    label='Observations through '+utc(end)+' UTC'
    v=dict(groups=groups,grid=grid,windows=windows,future=prices,label=label,links=links(names))
    title={1:'Checkpoint',5:'Decisions' if n<10 else 'Start'}[count]if release else'Preview'
    v['evidence']=sha(dump(INPUTS))
    page=html(v)
    license=get(FONT/'manrope-LICENSE.txt')
    for file in ('build.py','series.py'):get(FOLDER/file)
    packet=dict(count=count,n=n,page=title+'.html',sha256=sha(page),inputs=INPUTS)
    return {title+'.html':page,title+'.json':dump(packet),'manrope-LICENSE.txt':license}
def once(p,b):
    require(p.parent==p.parent.resolve()and p==p.resolve())
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    require(p.read_bytes()==b,'an edition exists with different contents')
def main(args):
    require(sys.version_info[:2]==(3,12)and __debug__)
    op,level,a,b,*proof=args
    require(op in ('stage','release','check')and level in ('draft','reviewed'))
    release=level=='reviewed'
    require((a,b)in [('1','0'),('5','2'),('5','10')])
    out=files(release,int(a),int(b))
    digest=sha(next(iter(out.values())))
    stage=FOLDER/('preview-'+digest[:12])
    if op=='stage':
        stage.mkdir(exist_ok=True)
        for name,blob in out.items():once(stage/name,blob)
    require(stage.resolve()==stage and {p.name for p in stage.iterdir()}==set(out))
    require(all((stage/k).read_bytes()==b for k,b in out.items()))
    if op!='stage':
        require(release and proof==[digest])
        if op=='release':
            DEST.mkdir(exist_ok=True)
            for k in reversed(list(out)):once(DEST/k,out[k])
        require(all(get(DEST/k)==b for k,b in out.items()))
    print(op,digest,next(iter(out)),len(next(iter(out.values()))))
if __name__=='__main__':main(sys.argv[1:])
