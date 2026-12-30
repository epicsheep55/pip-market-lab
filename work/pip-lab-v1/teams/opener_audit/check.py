"""PIP-66 independent public projection, marks and chronology review. Aggregate output only."""
from collections import namedtuple,Counter,defaultdict
from datetime import datetime,UTC
from decimal import Decimal
from itertools import groupby
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
import csv,ctypes,io,json,re,sys

OWN=Path(__file__).resolve().parent
LAB=OWN.parents[1]
EARLY=LAB/"opening_trial"
OLD=LAB/"pump_trial"
ARCHIVE=LAB.parents[1]/"tmp/pip63-sample"
sys.path.insert(0,str(EARLY))
import projection as proj

PROTOCOL="04f44da23726c82905aa30a5e90444fef857bbba12e7fe1242ff3b35fabea76c"
PRIOR="207e9380a5bf8ea2ad1096084509679a2fcbd940b827bc3d784b305786fe6ce1"
PROJECTION="19b901149ec7ecbcfe3c766fbccca870a607882860785a1e92e885a43a883d19"
INPUT="174360d63e239133f83bda057cd7cefc765d3f1466e688cd3a35e8d8a6dcc862"
ZIP="SOLUSDC-1m-2026-10-15.zip"
ARCHIVE_SHA="5aac9182a71d2cf67d1f69141d2c27a72faf60f5070e53c451fa9d36d31e9475"
WSOL="So"+"1"*40+"2"
DAY=int(datetime(2026,10,15,tzinfo=UTC).timestamp())
BEGIN,STOP=DAY+300,DAY+3000
LOCK=DAY+600
WINDOWS={"buy":LOCK+5,"sell":LOCK+905}
O=namedtuple("O","ts slot idx seq venue failed mint pool migration_pool mayhem token_2022 side pool_base_mint pool_quote_mint fee_lamports tip_lamports multi_hop")
D=namedtuple("D","slot idx seq venue instruction event_n token_amount_exact quote_amount_exact r1_exact r2_exact r3_exact lp_fee_bps lp_fee protocol_fee_bps protocol_fee creator_fee_bps creator_fee cashback_bps cashback quote_with_lp_fee user_quote_amount")
Event=namedtuple("Event","ts tx before after vector tag equal_fees_wrong_gross",defaults=(False,))
TAG=("formula","remainder","multi","zero","none")
GRADE=("absent","no_predecessor","same_transaction","event_exception","reserve_change","rate_change","priced")

def require(ok,reason):
    if not ok:raise ValueError(reason)

def safe(path):
    require(path.resolve()==path and not path.is_symlink() and path.is_file(),"local path")
    return path.read_bytes()

def sha(b):return sha256(b).hexdigest()
def digest(path):return sha(safe(path))
def encoded(v):return (json.dumps(v,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()
def clock(ts):return datetime.fromtimestamp(ts,UTC).isoformat().replace("+00:00","Z")
def counter(keys):return Counter(dict.fromkeys(keys,0))
def write_once(path,data):
    require(path.parent==OWN and path.resolve()==path,"destination")
    if not path.exists():
        with path.open("xb") as f:f.write(encoded(data))
    require(safe(path)==encoded(data),"receipt differs")
    print(path.name,digest(path))

def memory():
    class Info(ctypes.Structure):
        _fields_=[("cb",ctypes.c_ulong),("faults",ctypes.c_ulong)]+[(k,ctypes.c_size_t) for k in "peak current a b c d e f".split()]
    info=Info()
    info.cb=ctypes.sizeof(info)
    require(ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1),ctypes.byref(info),info.cb),"process measurements")
    require(0<info.peak<850000000,"working-set limit")
    return info.peak

def pins():
    require(__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,"interpreter")
    require(digest(EARLY/"Plan.md")==PROTOCOL and digest(OLD/"Design.json")==PRIOR,"protocol")
    require((BEGIN,STOP)==(proj.START,proj.END),"interval")
    prior=json.loads(safe(OLD/"Design.json"))
    for directory,category,items in [(OLD,"sources",["Plan.md","marks.py","collect.py"]),(LAB/"pump_sample","frozen_inputs",["events.py","accounting_v2.py"])]:
        for name in items:require(digest(directory/name)==prior[category][name],"prior sources")
    require(proj.table.COLUMNS["o"]==list(O._fields) and proj.table.COLUMNS["d"]==list(D._fields),"narrow projection")
    chunks=proj.chunks(PROJECTION,False)
    require(sha(proj.encode(chunks))==INPUT and len(chunks["ranges"])==61 and chunks["bytes"]==52885718,"range hashes")
    require(digest(ARCHIVE/ZIP)==ARCHIVE_SHA,"public SOL archive")
    return dict(design=PRIOR,plan=PROTOCOL,projection=PROJECTION,ranges=INPUT,compressed_bytes=chunks["bytes"],range_count=len(chunks["ranges"]),
                archive=ARCHIVE_SHA,checksum=digest(ARCHIVE/(ZIP+".CHECKSUM")),
                reviewer={name:digest(OWN/name) for name in ("Scope.md","check.py","synthetic.py")})

def reference_prices():
    require((ARCHIVE/ZIP).stat().st_size<=150000 and (ARCHIVE/(ZIP+".CHECKSUM")).stat().st_size<200,"archive size")
    content=safe(ARCHIVE/ZIP)
    expected=safe(ARCHIVE/(ZIP+".CHECKSUM")).decode("ascii").split()
    require(expected==[sha(content),ZIP] and expected[0]==ARCHIVE_SHA,"SOL checksum")
    with ZipFile(io.BytesIO(content)) as z:
        require(z.namelist()==[ZIP.replace(".zip",".csv")] and z.infolist()[0].file_size<600000,"SOL member")
        data=z.read(z.infolist()[0])
    bars=csv.reader(io.StringIO(data.decode("ascii")),strict=True)
    want={ts-5:key for key,ts in WINDOWS.items()}
    marks={}
    n=active=0
    for row in bars:
        start=DAY+60*n
        n+=1
        require(len(row)==12 and all(re.fullmatch(r"[0-9]+(?:[.][0-9]+)?",v) for v in row),"bar fields")
        end=(start+60)*1000000-1
        require(int(row[0])==start*1000000 and int(row[6])==end,"bar chronology")
        o,h,l,c,base=map(Decimal,row[1:6])
        quote,buy_base,buy_quote=map(Decimal,(row[7],row[9],row[10]))
        number=int(row[8])
        require(0<l<=min(o,c)<=max(o,c)<=h and 0<=buy_base<=base and 0<=buy_quote<=quote,"bar bounds")
        traded=number>0 and min(base,quote)>0
        active+=int(traded)
        if start+60 in want:
            key=want[start+60]
            micro=c*1000000
            require(traded and int(micro)==micro and end==WINDOWS[key]*1000000-5000001,"prior close")
            marks[key]=dict(open_utc=clock(start),close_microseconds=end,price=str(c),price_micro_usdc=int(micro),trades=number)
    require(n==1440 and set(marks)==set(WINDOWS),"mark coverage")
    return dict(archive=sha(content),body=sha(data),total=n,active=active,marks=marks)

def records(tag):
    cls=D if tag=="d" else O
    for table in proj.table.read(tag):
        require(tuple(table.schema.names)==cls._fields,"fields")
        memory()
        for block in table.to_batches(max_chunksize=3072):
            columns=(c.to_pylist() for c in block.columns)
            yield from map(cls._make,zip(*columns,strict=True))
        del table

def key(row):return row.slot,row.idx,row.seq

def ordered(tag,stats):
    prior=None
    previous_time=None
    for r in records(tag):
        now=key(r)
        require(min(now)>=0 and (prior is None or prior<now),"duplicate or reversed event")
        require(r.venue in ("pumpswap","curve"),"venue")
        if tag=="o":
            require(type(r.failed) is bool and r.side in ("buy","sell"),"trade labels")
            if prior is not None:
                require(previous_time<=r.ts and (prior[0]!=r.slot or previous_time==r.ts),"slot time")
            else:stats["projection_first_utc"]=clock(r.ts)
            previous_time=r.ts
        stats["projected_"+tag]+=1
        prior=now
        yield r
    if tag=="o":stats["projection_last_utc"]=clock(previous_time)

def union(stats):
    details=ordered("d",stats)
    next_d=next(details,None)
    first=True
    for r in ordered("o",stats):
        while next_d is not None and key(next_d)<key(r):
            require(first,"unmatched detail inside trade projection")
            stats["details_before_projection"]+=1
            next_d=next(details,None)
        first=False
        paired=next_d is not None and key(next_d)==key(r)
        d=next_d if paired else None
        if paired:
            require(d.venue==r.venue,"venue mismatch")
            next_d=next(details,None)
        require(paired!=r.failed,"failed match or missing detail")
        if r.ts<BEGIN or r.ts>=STOP:
            label="earlier" if r.ts<BEGIN else "later"
            stats[label+"_o"]+=1
            stats[label+"_paired_d"]+=int(paired)
            continue
        stats["attempts"]+=1
        stats["paired"]+=int(paired)
        stats["failed"]+=int(not paired)
        stats[r.venue+("_failed" if r.failed else "_landed")]+=1
        yield r,d
    stats["details_after_projection"]=int(next_d is not None)+sum(1 for _ in details)
    require(stats["projected_o"]==stats["earlier_o"]+stats["later_o"]+stats["attempts"],"trade accounting")
    require(stats["projected_d"]==stats["details_before_projection"]+stats["earlier_paired_d"]+stats["paired"]+
            stats["later_paired_d"]+stats["details_after_projection"],"detail accounting")
    require(min(stats[k] for k in ("earlier_o","later_o","earlier_paired_d","later_paired_d"))>0,"padding")

def candidate(t,d):
    if t.failed:return "failure"
    if t.venue=="curve":return "curve"
    if t.migration_pool is not True:return "other_pool"
    if not (t.pool and t.mint and t.mint==t.pool_base_mint and t.pool_quote_mint==WSOL):return "unbound"
    if min(d.r1_exact,d.r2_exact,d.r2_exact+d.r3_exact)<=0:return "empty"
    return "kept"

def fees(q,vector):return tuple((q*v+9999)//10000 for v in vector)

def event(t,d,diag):
    x,y,v=d.r1_exact,d.r2_exact,d.r3_exact
    asset,quote,net=d.token_amount_exact,d.quote_amount_exact,d.user_quote_amount
    rates=(d.lp_fee_bps,d.protocol_fee_bps,d.creator_fee_bps,d.cashback_bps)
    charges=(d.lp_fee,d.protocol_fee,d.creator_fee,d.cashback)
    buy=t.side=="buy"
    side=1 if buy else -1
    kind=("input" if d.instruction in ("buy_exact_quote_in","buy_exact_quote_in_v2","multi_hop_swap") else
          "output" if d.instruction in ("buy","buy_v2") else "sale" if d.instruction in ("sell","sell_v2") else "other")
    require(kind!="other" and (kind!="sale")==buy and type(t.multi_hop) is bool,"instruction")
    require(not buy or t.multi_hop==(d.instruction=="multi_hop_swap"),"route")
    require(all(type(vv) is int and vv>=0 for vv in (*charges,*rates,asset,quote,net,d.quote_with_lp_fee)) and (not buy or x>asset),"observed amounts")
    exact=kind=="input"
    actual=net if exact else quote
    basis=(quote*10000)//(10000+sum(rates)) if exact else actual
    components=fees(basis,rates)
    gross=min(basis,quote-sum(components)) if exact else actual
    amount_gap=(quote-net-sum(charges)) if exact else net-quote-side*sum(charges)
    lp_gap=d.quote_with_lp_fee-(actual+side*charges[0])
    if exact:
        usable=max(actual-1,0)
        shape_gap=asset-(x*usable)//(y+v+usable)
    else:
        denom=x-side*asset
        shape_gap=quote-(asset*(y+v)+(denom-1 if buy else 0))//denom
    suspect=bool(lp_gap or shape_gap or (amount_gap and not(exact and amount_gap==1)))
    form=suspect or components!=charges or actual!=gross
    remainder=amount_gap==1 and exact
    zero=min(actual,asset,quote)==0
    tag=next(label for label,flag in zip(TAG,(form,remainder,t.multi_hop,zero,True)) if flag)
    counts=diag[kind]
    counts["events"]+=1
    counts["signed_virtual_below_zero"]+=int(v<0)
    counts["signed_virtual_equal_zero"]+=int(v==0)
    counts["positive_creator_rate_zero_payment"]+=int(rates[2]>0 and charges[2]==0 and actual>0)
    counts["fee_failures_outside_creator_exception"]+=int(form and not (rates[2]>0 and charges[2]==0 and actual>0))
    counts["direct_ceiling_errors"]+=int(fees(actual,rates)!=charges)
    counts["revised_component_errors"]+=int(components!=charges)
    counts["gross_errors"]+=int(gross!=actual)
    counts["any_component_or_gross_error"]+=int(components!=charges or gross!=actual)
    special=exact and components==charges and gross!=actual
    counts["correct_fees_wrong_gross"]+=int(special)
    counts["correct_fees_wrong_gross_with_residual"]+=int(special and remainder)
    if exact:
        overlap=diag["exact_input_cross_tab"]
        glabel="same" if actual==gross else "lower_one" if actual==gross-1 else "higher_one" if actual==gross+1 else "lower_other" if actual<gross else "higher_other"
        rlabel="same" if amount_gap==0 else "plus_one" if amount_gap==1 else "other"
        label_parts=["fees_"+("match" if components==charges else "differ"),"recorded_gross_"+glabel,"spend_residual_"+rlabel,
                     "route" if t.multi_hop else "plain","zero" if zero else "positive"]
        overlap["/".join(label_parts)]+=1
        if special:
            s=diag["correct_fees_wrong_gross"]
            s["events"]+=1
            s["recorded_minus_forecast_gross_sum"]+=actual-gross
            s["recorded_minus_forecast_gross_min"]=min(s.get("recorded_minus_forecast_gross_min",actual-gross),actual-gross)
            s["recorded_minus_forecast_gross_max"]=max(s.get("recorded_minus_forecast_gross_max",actual-gross),actual-gross)
            s["gross_equal_spend_minus_fees"]+=int(gross==quote-sum(charges))
            s["gross_equal_provisional"]+=int(gross==basis)
            s["valid_observed_token_curve"]+=int(shape_gap==0)
            s["forecast_token_curve_differs"]+=int(asset!=x*max(gross-1,0)//(y+v+max(gross-1,0)))
    counts["spend_identity_errors"]+=int(suspect)
    counts["curve_identity_errors"]+=int(shape_gap!=0)
    counts["lp_identity_errors"]+=int(lp_gap!=0)
    counts["residual_one"]+=int(remainder)
    counts["multi"]+=int(t.multi_hop)
    counts["zero"]+=int(zero)
    counts["multiple_exclusions"]+=int(sum((form,remainder,t.multi_hop,zero))>=2)
    return Event(t.ts,(t.slot,t.idx),(x,y,v),(x-side*asset,y+side*d.quote_with_lp_fee,v),rates,tag,special)

def reconcile(before,now):
    x,y,v=before.after
    a,b,c=now.before
    return (a-x,b-y,c-v)

def label(before,now):
    if now is None:return "absent"
    if before is None:return "no_predecessor"
    if before.tx==now.tx:return "same_transaction"
    if before.tag!="none" or now.tag!="none":return "event_exception"
    dx,dy,dv=reconcile(before,now)
    if dx or dy+dv:return "reserve_change"
    if before.vector!=now.vector:return "rate_change"
    return "priced"

def window(ts):
    if BEGIN<=ts<LOCK:return "selection"
    for name,lo in WINDOWS.items():
        if lo<=ts<lo+60:return name
    return None

class Selection:
    def __init__(self):
        self.slots=Counter()
        self.txs=Counter()
        self.flags={}
        self.last={}
        self.in_window=Counter()
        self.pre_tags=counter(TAG)
        self.refs={name:{} for name in WINDOWS}
        self.order=None
        self.diagnostics=defaultdict(Counter)
        self.records=Counter()
        self.seen_slots=set()
        self.seen_txs=set()
        self.eq=Counter()
        self.eq_pools=set()
        self.eq_pre=set()
        self.eq_first={name:set() for name in WINDOWS}
    def lock(self):
        require(self.order is None and self.slots,"selection")
        self.order=sorted(self.slots,key=lambda k:(-self.slots[k],-self.txs[k],k))
    def observe(self,pool,e,flag):
        require(type(flag) is bool and BEGIN<=e.ts<STOP,"selection inputs")
        before=self.last.get(pool)
        which=window(e.ts)
        if e.ts>=LOCK and self.order is None:self.lock()
        if e.equal_fees_wrong_gross:
            self.eq["all_events"]+=1
            self.eq_pools.add(pool)
            if which=="selection":self.eq_pre.add(pool)
            self.eq[(which or "outside_windows")+"_events"]+=1
        if which=="selection":
            require(self.order is None,"future data in ranking")
            self.slots[pool]+=int(before is None or e.tx[0]!=before.tx[0])
            self.txs[pool]+=int(before is None or e.tx!=before.tx)
            self.flags[pool]=flag
            self.seen_slots.add(e.tx[0])
            self.seen_txs.add(e.tx)
            self.pre_tags[e.tag]+=1
        if which in WINDOWS:
            self.in_window[which+"_all_migration_events"]+=1
            if pool in self.slots:
                self.in_window[which+"_candidate_events"]+=1
                if pool not in self.refs[which]:
                    z=self.diagnostics[which]
                    z["nonclean_current"]+=int(e.tag!="none")
                    z["nonclean_previous"]+=int(before is not None and before.tag!="none")
                    z["previous_same_block_time"]+=int(before is not None and before.ts==e.ts)
                    z["previous_same_slot"]+=int(before is not None and before.tx[0]==e.tx[0])
                    z["previous_in_reference_window"]+=int(before is not None and before.ts>=WINDOWS[which])
                    z["previous_from_selection"]+=int(before is not None and before.ts<LOCK)
                    z["token_program_changed_since_selection"]+=int(flag!=self.flags[pool])
                    z["on_first_second"]+=int(e.ts==WINDOWS[which])
                    z["on_final_second"]+=int(e.ts==WINDOWS[which]+59)
                    z["correct_fees_wrong_gross_current"]+=int(e.equal_fees_wrong_gross)
                    z["correct_fees_wrong_gross_previous"]+=int(before is not None and before.equal_fees_wrong_gross)
                    if e.equal_fees_wrong_gross or (before is not None and before.equal_fees_wrong_gross):
                        self.eq_first[which].add(pool)
                    self.refs[which][pool]=label(before,e)
        self.last[pool]=e
        self.records[pool]+=1
    def finish(self):
        lead=self.order[0]
        qty=len(self.order)
        ranking=dict(choices=qty,pre_slots=sum(self.slots.values()),pre_transactions=sum(self.txs.values()),
             unique_active_slots=len(self.seen_slots),unique_transactions=len(self.seen_txs),preselection_events=sum(self.pre_tags.values()),
             event_quality=self.pre_tags,modern=sum(self.flags.values()),outside=len(self.last)-qty,
             lead_slots_ties=sum(q==self.slots[lead] for q in self.slots.values()),
             lead_joint_ties=sum((self.slots[k],self.txs[k])==(self.slots[lead],self.txs[lead]) for k in self.order),
             lead=dict(slots=self.slots[lead],transactions=self.txs[lead],modern=self.flags[lead],
                  references={g:self.refs[g].get(lead,"absent") for g in WINDOWS}))
        groups={k:counter(GRADE) for k in WINDOWS}
        joint=Counter()
        for p in self.order:
            b,s=(self.refs[k].get(p,"absent") for k in ("buy","sell"))
            groups["buy"][b]+=1
            groups["sell"][s]+=1
            joint[b+"/"+s]+=1
        require(sum(joint.values())==qty and all(sum(z.values())==qty for z in groups.values()),"candidate partition")
        self.eq["affected_pools"]=len(self.eq_pools)
        self.eq["affected_preselection_pools"]=len(self.eq_pre)
        self.eq["leader_any_selection_event"]=int(lead in self.eq_pre)
        for k in WINDOWS:
            self.eq[k+"_first_pairs_affected"]=len(self.eq_first[k])
            self.eq[k+"_leader_pair_affected"]=int(lead in self.eq_first[k])
        return dict(ranking=ranking,quotes=groups,paired_quality=joint,event_windows=self.in_window,first_seen=self.diagnostics,
                    correct_fees_wrong_gross=self.eq)

def run():
    seal=pins()
    require(seal==json.loads(safe(OWN/"Seal.json"))["pins"],"reviewer seal")
    prices=reference_prices()
    projection=Counter()
    grouped=defaultdict(Counter)
    clock_count=Counter()
    landed=Counter()
    decisions=counter(("failure","curve","other_pool","unbound","empty","kept"))
    quality=counter(TAG)
    amounts=defaultdict(Counter)
    route_groups=Counter()
    links=defaultdict(Counter)
    changes=set()
    component_changes=set()
    selection=Selection()
    identity={}
    mints=set()
    all_pools=set()
    all_mints=set()
    meta=Counter()
    for tx,block in groupby(union(projection),lambda v:v[0][1:3]):
        legs=list(block)
        row=legs[0][0]
        if row.ts>=LOCK and selection.order is None:selection.lock()
        venues={t.venue for t,d in legs}
        group=(row.venue if len(venues)==1 else "mixed")+("_failed" if row.failed else "_landed")
        n=len(legs)
        fee,tip=row.fee_lamports,row.tip_lamports
        require(fee>=0 and (tip is None if row.failed else tip>=0),"charge availability")
        require(all((t.ts,t.failed,t.fee_lamports,t.tip_lamports)==(row.ts,row.failed,fee,tip) for t,d in legs),"charge or state mismatch")
        tx_kept=0
        venue_ord=Counter()
        for i,(t,d) in enumerate(legs):
            require(i==t.seq,"sequence jump")
            clock_count[t.ts]+=1
            if d is not None:
                require(d.event_n==venue_ord[t.venue],"event ordinal")
                venue_ord[t.venue]+=1
                landed[t.ts]+=1
            if t.failed:require(t.pool is None and t.migration_pool is None,"failed pool")
            reason=candidate(t,d)
            decisions[reason]+=1
            if t.venue=="pumpswap" and not t.failed:
                require(t.pool and t.mint and type(t.migration_pool) is bool,"missing market")
                all_pools.add(t.pool)
                all_mints.add(t.mint)
                status=(t.mint,t.pool_base_mint,t.pool_quote_mint,t.migration_pool)
                require(identity.setdefault(t.pool,status)==status,"pool identity")
                if reason=="other_pool":
                    meta["non_migration_"+("wsol_base" if t.pool_base_mint==WSOL else "wsol_quote" if t.pool_quote_mint==WSOL else "neither")]+=1
            if reason!="kept":continue
            tx_kept+=1
            e=event(t,d,amounts)
            quality[e.tag]+=1
            meta["modern"]+=int(t.token_2022 is True)
            meta["mayhem"]+=int(t.mayhem is True)
            route_groups[("routed" if t.multi_hop else "ordinary")+"/"+d.instruction+"/"+t.side]+=1
            mints.add(t.mint)
            before=selection.last.get(t.pool)
            if before:
                dx,dy,dv=reconcile(before,e)
                changed=bool(dx or dy+dv)
                if changed:changes.add(t.pool)
                if dx or dy or dv:component_changes.add(t.pool)
                where="same_transaction" if tx==before.tx else "same_slot_other_transaction" if tx[0]==before.tx[0] else "other_slot"
                for label0 in ("all",where):
                    z=links[label0]
                    z["pairs"]+=1
                    z["any_component"]+=int(bool(dx or dy or dv))
                    z["base"]+=int(dx!=0)
                    z["real"]+=int(dy!=0)
                    z["virtual"]+=int(dv!=0)
                    z["offsets"]+=int(dy!=0 and dy==-dv)
                    z["effective"]+=int(dy+dv!=0)
                    z["base_or_effective"]+=int(changed)
                    z["base_and_effective"]+=int(dx!=0 and dy+dv!=0)
                    z["rate_vector_difference"]+=int(before.vector!=e.vector)
                    z["correct_fees_wrong_gross_predecessor"]+=int(before.equal_fees_wrong_gross)
                    z["reserve_change_after_correct_fees_wrong_gross"]+=int(changed and before.equal_fees_wrong_gross)
            selection.observe(t.pool,e,t.token_2022)
        for lab in ("all",group):
            z=grouped[lab]
            z["rows"]+=n
            z["transactions"]+=1
            z["several_rows"]+=int(n>1)
            z["fee"]+=fee
            z["known_tips"]+=tip or 0
            z["unknown_tips"]+=int(tip is None)
            z["extra_charged_by_rows"]+=(n-1)*fee
            z["extra_known_tips_by_rows"]+=(tip or 0)*(n-1)
            z["touches_migration"]+=int(tx_kept>0)
            z["single_migration_leg"]+=int(tx_kept==n==1)
    require(min(clock_count)==BEGIN and max(clock_count)==STOP-1,"slice edges")
    for lab,observations in (("observed",clock_count),("landed",landed)):
        projection[lab+"_empty_seconds"]=STOP-BEGIN-len(observations)
        projection[lab+"_opening_second"]=observations[BEGIN]
        projection[lab+"_closing_second"]=observations[STOP-1]
    require(projection["attempts"]==sum(decisions.values())==grouped["all"]["rows"]==sum(clock_count.values()),"full accounting")
    require(projection["paired"]==sum(landed.values())==projection["attempts"]-decisions["failure"],"completed")
    require(decisions["kept"]==sum(quality.values())==sum(route_groups.values())==links["all"]["pairs"]+len(selection.last),"migration accounting")
    require(sum(amounts["exact_input_cross_tab"].values())==amounts["input"]["events"],"gross accounting")
    require(sum(grouped[k]["transactions"] for k in grouped if k!="all")==grouped["all"]["transactions"],"transactions")
    meta.update(dict(migration_pools=len(selection.last),migration_mints=len(mints),pump_pools=len(all_pools),pump_mints=len(all_mints),
            pools_with_base_or_effective_change=len(changes),pools_with_component_change=len(component_changes),
            pools_single=sum(v==1 for v in selection.records.values()),pools_max=max(selection.records.values())))
    observation=selection.finish()
    require(seal==pins(),"changed inputs")
    return dict(seal=digest(OWN/"Seal.json"),time=dict(start=clock(BEGIN),ranking_stop=clock(LOCK),
                    buy=clock(WINDOWS["buy"]),sell=clock(WINDOWS["sell"]),stop=clock(STOP)),
                sol_prices=prices,coverage=projection,transactions=grouped,filters=decisions,groups=quality,
                population=meta,amounts=amounts,route_groups=route_groups,transitions=links,selection=observation)

if __name__=="__main__":
    if sys.argv[1:]==["seal"]:
        write_once(OWN/"Seal.json",dict(utc=datetime.now(UTC).isoformat(),pins=pins()))
    elif sys.argv[1:]==["check"]:
        result=run()
        write_once(OWN/"Receipt.json",result)
        print("Working set peak",memory())
    else:raise ValueError("seal or check")
