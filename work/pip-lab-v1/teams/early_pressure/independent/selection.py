"""Select on preceding observations, retaining all active tapes to measure exclusions."""
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction


def require(test, label):
    if not test:
        raise ValueError(label)


def pressure(masks):
    terms = []
    for minute in masks:
        only = Counter(minute.values())
        terms.append(Fraction(only[1]-only[2], 2+len(minute)))
    return sum(terms)-max(0,max(terms))


def view(prior, latest, model):
    if prior is None:
        return "no_predecessor"
    if latest["tx"]==prior["tx"]:
        return "same_transaction"
    if (prior["tag"],latest["tag"])!=("none","none"):
        return "event_exception"
    if latest["prior"]!=prior["post"]:
        return "reserve_change"
    if latest["rates"]!=prior["rates"]:
        return "rate_change"
    return model.View(*latest["prior"], latest["physical"], latest["rates"])


@dataclass(repr=False)
class Pool:
    key: object
    asset: object
    all_slots: list = field(default_factory=lambda:[set() for _ in range(5)])
    masks: list = field(default_factory=lambda:[{} for _ in range(5)])
    prior: object = None
    last: object = None
    extended: bool = False
    times: dict = field(default_factory=dict)
    tape: list = field(default_factory=lambda:["absent"]*16)
    rejection: str|None = None
    metric: tuple|None = None
    score: Fraction|None = None

    def observe(self, second, event, node):
        index = second//60
        require(self.asset==event.mint and self.key==event.pool,"Pool identity drift")
        self.extended = event.token_2022
        self.all_slots[index].add(event.slot)
        if node["tag"]=="none":
            flags = self.masks[index]
            bit = {"buy":1,"sell":2}[event.side]
            flags[event.slot] = flags.get(event.slot,0) | bit
        self.prior, self.last = self.last, node

    def finalize(self):
        self.metric = (min(map(len,self.all_slots)),sum(map(len,self.all_slots)))
        self.score = pressure(self.masks)

    def rejection_reason(self, model, price):
        if not all(self.masks):
            return "missing_clean_minute"
        sellers = {slot for mask in self.masks[-2:] for slot,flag in mask.items() if flag&2}
        if len(sellers)<2:
            return "thin_sells"
        snap = view(self.prior,self.last,model)
        if isinstance(snap,str):
            return "reference_"+snap
        lot = model.acquire(snap,price,75)
        if isinstance(lot,str):
            return "purchase_"+lot
        back = model.sell(snap,lot,price,75)
        return "reverse_"+back if isinstance(back,str) else None

    def tick(self, second, event, node, model):
        require(event.mint==self.asset,"Asset changed after selection")
        j = (second-305)//60
        if 0 <= j <= 15 and j not in self.times:
            self.times[j] = second
            self.tape[j] = view(self.last,node,model)
        self.last = node


def first_by_asset(ordered):
    choices = {}
    for pool in ordered:
        choices.setdefault(pool.asset,pool)
    return list(choices.values())


def overlap(left,right):
    return {"pools":len({p.key for p in left}&{p.key for p in right}),
            "assets":len({p.asset for p in left}&{p.asset for p in right})}


class Selection:
    def __init__(self, model, shift, marks):
        self.shift = shift
        self.model = model
        self.prices = [marks[shift+300+60*j] for j in range(16)]
        self.frozen = False
        self.books = {}

    def accept(self, absolute, event, node):
        second = absolute-self.shift
        if not 0<=second<1265:
            return
        if second<300:
            require(not self.frozen,"Late selection event")
            if event.pool not in self.books:
                self.books[event.pool] = Pool(event.pool,event.mint)
            self.books[event.pool].observe(second,event,node)
            return
        if not self.frozen:
            self.seal()
        if event.pool in self.active:
            self.books[event.pool].tick(second,event,node,self.model)

    def seal(self):
        require(not self.frozen,"Repeated selection")
        self.frozen = True
        for pool in self.books.values():
            pool.finalize()
        # Python's stable sort preserves activity order on any subsequent tied score.
        chosen = [p for p in self.books.values() if p.metric[0]>0]
        self.raw = sorted(chosen, key=lambda p:(-p.metric[0],-p.metric[1],p.key))
        self.active = {p.key for p in self.raw}
        self.earlier = first_by_asset(self.raw)[:3]
        self.eligible = []
        self.excluded = []
        held = set()
        for pool in self.raw:
            pool.rejection = pool.rejection_reason(self.model,self.prices[0])
            if pool.rejection is None and pool.asset in held:
                pool.rejection = "duplicate_asset"
            if pool.rejection is not None:
                self.excluded.append(pool)
            else:
                self.eligible.append(pool)
                held.add(pool.asset)
        self.order = sorted(self.eligible, key=lambda p:p.score, reverse=True)
        self.top = {"activity":self.eligible[:3],"pressure":self.order[:3]}
        require(len(self.eligible)+len(self.excluded)==len(self.raw),"Screening mismatch")

    def prior_check(self, prior):
        if not self.frozen:
            self.seal()
        require(prior["preselection"]==len(self.books),"Selection coverage")
        require(prior["eligible"]==len(self.raw),"Active coverage")
        pairs = [{"minimum":p.metric[0],"total":p.metric[1]} for p in self.earlier]
        require(prior["slots"]==pairs,"Previous activity ranking")
        old = [dict(Counter(v if isinstance(v,str) else "valid" for v in p.tape)) for p in self.earlier]
        require(prior["quality"]==old,"Previous observation coverage")

    def stats(self):
        exclusions = Counter(p.rejection for p in self.excluded)
        retained = {p.key for p in self.eligible}
        activity_rank = {p.key:i for i,p in enumerate(self.eligible,1)}
        pressure_rank = {p.key:i for i,p in enumerate(self.order,1)}
        return dict(all_pools=len(self.books), active=len(self.raw), excluded=len(self.excluded),
                    exclusions=dict(exclusions), eligible=len(self.eligible),
                    positive_scores=sum(p.score>0 for p in self.eligible),
                    zero_scores=sum(p.score==0 for p in self.eligible),
                    old_survivors=sum(p.key in retained for p in self.earlier),
                    overlap=overlap(*self.top.values()),
                    earlier_overlap={name:overlap(basket,self.earlier) for name,basket in self.top.items()},
                    top_metrics={k:[dict(activity_rank=activity_rank[p.key],
                                        pressure_rank=pressure_rank[p.key],
                                        weakest=p.metric[0], total=p.metric[1]) for p in selection]
                                  for k,selection in self.top.items()})
