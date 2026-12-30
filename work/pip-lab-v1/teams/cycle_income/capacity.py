"""A per-name opportunity-count ceiling, ignoring the three-place limit."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import interpreter,HOME,DAY,SYMS,load,require,pin,table,read,save,sha
from portfolio import PRIMARY,FRESH,BP,ranks
from experiment import code_spec
from draw import FIRST
import csv,json,itertools,random
PLAN="47ac0f98d3fbe09a642be8469e902bb5a6ec5cd5244f6cc86b4836828410387a"

def commitment():
    base=json.loads(read(HOME/"Results.json",FIRST))
    require(pin("Code.json",code_spec())==base["code"],"originals")
    read(HOME/"CountPlan.md",PLAN)
    read(HOME/"Accounts.csv",base["outputs"]["Accounts.csv"])
    return {"script":sha(read(HOME/"capacity.py")),"prior":FIRST,"spec":PLAN}

def witness(candidates):
    # Each subgroup shares a day. The chosen endpoint cannot precede another lot's buy.
    chosen=None;selections=0
    journal=[]
    for start,stop,reason in sorted(candidates,key=lambda r:(r[1],r[0])):
        if chosen is None or start>chosen:
            selections+=1;chosen=stop
        require(start<=chosen<=stop,"coverage")
        journal.append((start,stop,reason,chosen))
    return selections,journal

def challenge():
    rng=random.Random(221)
    for k in range(300):
        cases=[(a,a+rng.randint(0,10),"toy")for a in rng.sample(range(16),rng.randrange(10))]
        answer,rows=witness(cases)
        valid=0
        for n in range(1,len(cases)+1):
            if any(all(a[1]<b[0]or a[0]>b[1]for a,b in itertools.combinations(c,2))
                   for c in itertools.combinations(cases,n)):valid=n
            else:break
        require(answer==valid and len(rows)==len(cases),"brute force mismatch")
    return 300

def end_of(bars,s,entry,finish,reviews):
    threshold=85*bars[entry].op
    now=entry
    while now<=finish:
        if now!=entry:
            if 100*bars[now].op<=threshold:return (entry,now,"gap")
            if now in reviews and s not in reviews[now][:5]:return (entry,now,"rank")
        if 100*bars[now].low<=threshold:return (entry,now,"stop")
        if now==finish:return (entry,now,"end")
        now+=DAY
    raise ValueError("invalid future")
def calculate(prices,label,begin,finish):
    reviews={}
    day=begin
    while day<=finish-6*DAY:
        if day.weekday()==0:reviews[day]=ranks(prices,day,SYMS)
        day+=DAY
    intervals=[];total=0
    for s in SYMS:
        possible=[end_of(prices[s],s,d,finish,reviews)for d,rank in reviews.items()if len(rank)>=6 and s in rank[:3]]
        count,rows=witness(possible)
        intervals.extend([[label,s,*row]for row in rows])
        total+=count
    return total,intervals

def score(create):
    lock=pin("CountSeal.json",commitment())
    prices,_=load()
    prior=json.loads(read(HOME/"Results.json",FIRST))
    def records(f):return csv.DictReader(read(HOME/f,prior["outputs"][f]).decode("ascii").splitlines())
    sales={(row["period"],int(row["bp"])):int(row["sales"]) for row in records("Accounts.csv") if row["case"]=="keep"}
    count=[];allrows=[]
    for label,(start,end) in (PRIMARY|FRESH).items():
        upper,group=calculate(prices,label,start,end)
        n=[sales[label,bp] for bp in BP]
        require(max(n)<=upper<=len(group),"bound")
        count.append([label,len(group),upper,*n])
        allrows.extend(group)
    admissions={(x[0],x[1],str(x[2]),str(x[3]),x[4])for x in allrows}
    for row in records("Sales.csv"):
        if row['case'] in ('keep','pay'):
            require(tuple(row[k]for k in ('period','symbol','buy','sell','reason')) in admissions,"actual sale absent")
    summary=save("Count.csv",table("period candidates upper actual20 actual50".split(),count),create)
    raw=save("Intervals.csv",table("period symbol buy sell reason witness".split(),allrows),create)
    require(pin("CountSeal.json",commitment())==lock,"measurement changed")
    result=save("CountResults.json",dict(seal=lock,trials=challenge(),summary=summary,intervals=raw,
               rows=len(allrows),highest_fresh=max(x[2]for x in count[3:])),create)
    print("count",result,count[:3],"maximum starts",max(count[3:],key=lambda x:x[1]),
          "maximum bound",max(count[3:],key=lambda x:x[2]),"over",sum(x[2]>=100 for x in count[3:]))
if __name__=="__main__":
    interpreter()
    stage,=sys.argv[1:]
    if stage=="lock":print("lock",pin("CountSeal.json",commitment(),True),"synthetic cases",challenge())
    elif stage in ("score","check"):score(stage=="score")
    else:raise ValueError("lock, score or check")
