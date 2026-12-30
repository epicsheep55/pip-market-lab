"""Pairwise assignment and proof comparison for PIP-447. No files outside this folder are written."""
from pathlib import Path
from collections import Counter
from itertools import combinations
import ast,csv,hashlib,io,json,math,re,runpy,sys,unicodedata

HERE=Path(__file__).resolve().parent
INV=runpy.run_path(str(HERE/'census.py'))
require=INV['require']
def digest(x):
    return hashlib.sha256(x.encode('utf8')).hexdigest()
def space(s):
    return ' '.join(re.findall(r'[^\W_]+',unicodedata.normalize('NFKC',s).casefold()))
def normal(filename,s):
    suffix=Path(filename).suffix.lower()
    if suffix=='.py':
        tree=ast.parse(s)
        for n in ast.walk(tree):
            if isinstance(n,(ast.Module,ast.AsyncFunctionDef,ast.FunctionDef,ast.ClassDef)) and ast.get_docstring(n,clean=False)!=None:n.body=n.body[1:]
        return ast.dump(tree,include_attributes=False)
    if suffix=='.json':return json.dumps(json.loads(s,object_pairs_hook=INV['unique']),sort_keys=True,separators=(',',':'))
    if suffix=='.csv':return json.dumps(list(csv.reader(io.StringIO(s))))
    return space(re.sub(r'\]\([^)]+\)',']',s))
def grams(text,n):
    words=text.split()
    return set(zip(*(words[j:] for j in range(n))))
def similar(a,b):
    if not a or not b:return 0,0,0
    n=len(a&b);return round(n/(len(a)+len(b)-n),5),round(n/min(len(a),len(b)),5),n
def report(strict):
    info=INV['build'](strict)
    items=info['owners']
    groups={}
    for row in items:
        path=INV['safe_file'](HERE.parent,row['file'])
        raw=path.read_bytes()
        require(hashlib.sha256(raw).hexdigest()==row['sha256'],'Evidence changed')
        content=raw.decode('utf-8-sig')
        logical=normal(path,content)
        require(bool(logical.strip()),row['owner']+' has no substance')
        task=space(row['task'])
        require(len(task)>4,task)
        groups[row['owner']]=dict(path=path,file=row['file'].casefold(),content=digest(logical),task=task,words=INV['words'](task),phrases=grams(space(content),7),raw=row['sha256'])
    conflicts=[]; ranking=[]; cross=0; separate=Counter()
    for (one,a),(two,b) in combinations(groups.items(),2):
        pair=one+' <> '+two
        for k in ('file','raw','content','task'):
            if a[k]==b[k]:conflicts.append([pair,k])
        # Resolve links and catch aliases even when file names differ.
        if a['path'].samefile(b['path']):conflicts.append([pair,'same physical file'])
        label,_,_=similar(a['words'],b['words'])
        j,sub,n=similar(a['phrases'],b['phrases'])
        different=one.split('/')[0]!=two.split('/')[0]
        cross+=int(different)
        ranking.append((one,two,label,j,sub,n,'between' if different else 'within'))
    if strict:
        require(len(groups)==128 and len(ranking)==8128,'Incomplete roster')
        require(not conflicts,conflicts)
    tops={}
    for key,i in [('task_terms',2),('file_seven_word_overlap',3),('shorter_file_coverage',4)]:
        tops[key]=[a for a in sorted(ranking,key=lambda a:(-a[i],a[0],a[1])) if a[i]>0][:10]
    return {'owners':len(groups),'pairs':len(ranking),'between_teams':cross,'within_teams':len(ranking)-cross,
            'conflicts':conflicts,'columns':['first','second','task_jaccard','proof_jaccard','proof_containment','common_7grams','team_boundary'],
            'top':tops,'flags':[r for r in ranking if r[2]>=.18 or r[3]>=.12 or r[4]>=.35],
            'operator_note':'These scores prioritize manual checks. Shared input or different wording cannot establish whether two decisions are distinct.'},ranking
def writeout(strict):
    data,rows=report(strict)
    if not strict:
        print(data['owners'],data['pairs'],data['conflicts'],len(data['flags']))
        for k,v in data['top'].items():print(k,v[:4])
        return
    f=io.StringIO();w=csv.writer(f,lineterminator='\n')
    w.writerow(data['columns']);w.writerows(rows)
    files={'Pairs.csv':f.getvalue(),'Comparison.json':json.dumps(data,indent=2,ensure_ascii=False)+'\n'}
    if sys.argv[1:]==['write']:
        require(all(not (HERE/file).exists() for file in files),'Existing comparison')
        for name,s in files.items():
            with (HERE/name).open('xb') as out:out.write(s.encode('utf8'))
    for name,s in files.items():require((HERE/name).read_bytes()==s.encode('utf8'),name+' mismatch')
    print(data['owners'],'proofs,',data['pairs'],'pairs,',data['within_teams'],'within,',data['between_teams'],'between,',len(data['conflicts']),'collisions,',len(data['flags']),'pairs flagged for reading')
if __name__=='__main__':
    require(sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and sys.version_info[:2]==(3,12),'Use Python 3.12 -B -I -S')
    require(sys.argv[1:] in ([],['write'],['status']),'unknown option')
    writeout(sys.argv[1:]!=['status'])
