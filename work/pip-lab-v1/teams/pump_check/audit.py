"""PIP-63. Independent streaming event, network-charge and reserve checks. Local data only."""
from collections import Counter, defaultdict, namedtuple
from datetime import datetime, UTC
from pathlib import Path
import ctypes
import json
import sys

FOLDER=Path(__file__).resolve().parent
ROOT=FOLDER.parents[1]/"pump_sample"
sys.path.insert(0,str(ROOT))
from columns import read, fetch, prepare, encode, sha, HERE, CACHE

PROJECTION="5ccd4e710462e7fccdbd6fe618f2c01ad0f1b08a80064295038fe1df7d31859b"
INPUT="ebbcb61bfbe58599f793d34de8c8bae8a8ca0cecc635d5214b5f49086ef5a45f"
PLAN="22d7c99fc48f0794c8a197434e36372c20c1d9b03138a10299a56345fba7fe24"
SCOPE="c0e8edd8a40b0de815f19a54bdde1ff1b4730ba98e4d0dc14ae52a17a458fbf9"
START=int(datetime(2026,10,15,23,15,tzinfo=UTC).timestamp())
END=START+2700
Trade=namedtuple("Trade","ts slot idx seq venue failed mint pool migration_pool mayhem token_2022 side pool_base_mint pool_quote_mint fee_lamports tip_lamports multi_hop")
Details=namedtuple("Details","slot idx seq venue instruction event_n token_amount_exact quote_amount_exact r1_exact r2_exact r3_exact lp_fee_bps lp_fee protocol_fee_bps protocol_fee creator_fee_bps creator_fee cashback_bps cashback quote_with_lp_fee user_quote_amount")
KNOWN={"sell","sell_v2","buy","buy_v2","buy_exact_quote_in","buy_exact_quote_in_v2","buy_exact_sol_in","multi_hop_swap","boost_buy_and_burn"}
NETWORK_KEYS=("transactions","rows","multirow_transactions","network_once","network_repeated_by_row","fee_excess",
              "tips_once_known","tips_repeated_by_row","tip_excess","unknown_fee_transactions","unknown_tip_transactions",
              "conflicting_fees","conflicting_tips","includes_eligible","only_eligible","single_eligible_trade")
WSOL_BASE="So"+"1"*40+"2"
BATCH=4096


def check(ok,context):
    if not ok:raise ValueError(context)

def localhash(p):
    check(p.resolve()==p and p.is_file() and not p.is_symlink(),"local path")
    return sha(p.read_bytes())

def preflight():
    check(sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode,"Python 3.12 -B -I -S")
    check(HERE==ROOT and localhash(HERE/"Plan.md")==PLAN and localhash(FOLDER/"Scope.md")==SCOPE,"definitions")
    plan=prepare()
    check(sha(encode(plan))==PROJECTION,"projection pin")
    check(plan["projected"]=={"t":list(Trade._fields),"d":list(Details._fields)},"projection fields")
    check("2026-12-26" in (CACHE/"README.md").read_text("utf-8"),"data correction")
    raw=fetch(PROJECTION,online=False)
    check(sha(encode(raw))==INPUT,"local ranges")
    return dict(method=PROJECTION,input=INPUT,definition=PLAN,independent_scope=SCOPE,docs=plan["docs"],
                source_revision=plan["revision"],ranges=plan["ranges"],compressed_bytes=plan["bytes"],
                code=localhash(Path(__file__)),tests=localhash(FOLDER/"test_audit.py"))

def memory():
    # Current process only. Never query another process or its environment.
    class Metrics(ctypes.Structure):
        _fields_=[("size",ctypes.c_uint32),("faults",ctypes.c_uint32)]+[(field,ctypes.c_size_t) for field in
            ("peak","working","peak_pool","pool","peak_unpaged","unpaged","swap","peak_swap")]
    data=Metrics()
    data.size=ctypes.sizeof(data)
    check(ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1),ctypes.byref(data),data.size),"working set")
    check(0<data.peak<850000000,"RAM limit")
    return data.peak

def table_rows(kind,cls):
    for table in read(kind):
        check(tuple(table.schema.names)==cls._fields,"fields")
        memory()
        for batch in table.to_batches(max_chunksize=BATCH):
            values=(c.to_pylist() for c in batch.columns)
            yield from map(cls._make,zip(*values))
        del table

def iso(t):return datetime.fromtimestamp(t,UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

def blank(keys):return Counter(dict.fromkeys(keys,0))

def record_residual(counter,label,value):
    counter[label+("_zero" if value==0 else "_plus_one" if value==1 else "_minus_one" if value==-1 else "_other")]+=1
    if value:
        counter[label+"_min"]=min(counter.get(label+"_min",value),value)
        counter[label+"_max"]=max(counter.get(label+"_max",value),value)
    counter[label+"_sum"]+=value

def ceildiv(a,b):return -(-a//b)

def category(t,d):
    if t.side=="sell":
        if d.instruction=="multi_hop_swap":return "route_sell"
        if d.instruction in ("sell","sell_v2"):return "sell"
    if t.side=="buy":
        if d.instruction=="multi_hop_swap":return "route_exact_in"
        if d.instruction in ("buy_exact_quote_in","buy_exact_quote_in_v2"):return "exact_in"
        if d.instruction in ("buy","buy_v2"):return "exact_out"
    return "unsupported"


def eligible(t,d):
    if t.failed:return "failed"
    if t.venue!="pumpswap":return "curve"
    if t.migration_pool is None:return "migration_unknown"
    if not t.migration_pool:return "not_migration"
    if not t.pool or not t.mint:return "missing_pool_or_mint"
    if t.mint!=t.pool_base_mint:return "mismatched_base"
    if t.pool_quote_mint!=WSOL_BASE:return "other_quote"
    if d is None:return "missing_detail"
    if d.venue!=t.venue:return "incompatible_detail"
    x,y,v=d.r1_exact,d.r2_exact,d.r3_exact
    if None in (x,y,v):return "missing_reserves"
    if x<=0 or y<=0:return "nonpositive_reserves"
    if y+v<=0:return "nonpositive_virtual_adjusted"
    return "eligible"


class Group:
    __slots__="key","timestamp","n","venue","failed","fee","tip","fee_conflict","tip_conflict","fee_sum","tip_sum","eligible","events","tx_seq_gap","mayhem","routed"
    def __init__(self,t):
        self.key=t.slot,t.idx
        self.timestamp=t.ts
        self.venue=t.venue
        self.failed=t.failed
        self.fee=t.fee_lamports
        self.tip=t.tip_lamports
        self.n=self.fee_sum=self.tip_sum=self.eligible=0
        self.fee_conflict=self.tip_conflict=self.tx_seq_gap=self.mayhem=self.routed=False
        self.events={}

    def add(self,t,d,ok):
        check(self.timestamp==t.ts,"transaction spans timestamps")
        self.tx_seq_gap|=t.seq!=self.n
        if self.venue!=t.venue:self.venue="mixed"
        if self.failed!=t.failed:self.failed=None
        self.fee_conflict|=self.fee!=t.fee_lamports
        self.tip_conflict|=self.tip!=t.tip_lamports
        self.fee_sum+=t.fee_lamports or 0
        self.tip_sum+=t.tip_lamports or 0
        self.n+=1
        self.eligible+=int(ok)
        self.mayhem|=t.mayhem is True
        self.routed|=t.multi_hop is True
        if d is None:return "unpaired"
        last=self.events.get(t.venue,-1)
        self.events[t.venue]=d.event_n
        if d.event_n is None or last is None:return "missing_event_ordinal"
        return "ordinal_nonincreasing" if last>=d.event_n else "ordinal_jump" if last+1<d.event_n else "ordinal_contiguous"

    def finish(self,networks,fee_hist,tip_hist):
        outcome="failed" if self.failed is True else "landed" if self.failed is False else "mixed"
        label=self.venue+"_"+outcome
        cohorts=["all",label]
        if self.eligible:
            cohorts.append("touches_eligible_including_mixed")
            if self.venue=="pumpswap" and outcome=="landed":
                cohorts.append("touches_eligible_pure_pumpswap")
                if self.n==self.eligible:cohorts.append("only_eligible_legs")
                if self.n==1:cohorts.append("one_eligible_leg_only")
        for name in cohorts:
            stats=networks[name]
            stats["transactions"]+=1
            stats["rows"]+=self.n
            stats["multirow_transactions"]+=int(self.n>1)
            stats["largest_leg_count"]=max(self.n,stats["largest_leg_count"])
            stats["nonconsecutive_sequences"]+=int(self.tx_seq_gap)
            stats["includes_eligible"]+=int(self.eligible>0)
            stats["only_eligible"]+=int(self.eligible==self.n)
            stats["single_eligible_trade"]+=int(self.n==self.eligible==1)
            stats["with_route"]+=int(self.routed)
            stats["conflicting_fees"]+=int(self.fee_conflict)
            stats["conflicting_tips"]+=int(self.tip_conflict)
            if self.fee is None or self.fee_conflict:stats["unknown_fee_transactions"]+=1
            else:
                stats["network_once"]+=self.fee
                stats["network_repeated_by_row"]+=self.fee_sum
                stats["fee_excess"]+=self.fee_sum-self.fee
                if name in ("curve_landed","curve_failed","pumpswap_landed","pumpswap_failed","one_eligible_leg_only"):
                    fee_hist[name][self.fee]+=1
            if self.tip is None or self.tip_conflict:stats["unknown_tip_transactions"]+=1
            else:
                stats["tips_once_known"]+=self.tip
                stats["tips_repeated_by_row"]+=self.tip_sum
                stats["tip_excess"]+=self.tip_sum-self.tip
                stats["positive_tip_transactions"]+=int(self.tip>0)
                if name in ("curve_landed","pumpswap_landed","one_eligible_leg_only"):tip_hist[name][self.tip]+=1


def quantiles(hist):
    length=sum(hist.values())
    cutoffs={name:ceildiv(length*percent,100) for name,percent in (("p50",50),("p90",90),("p99",99))}
    output={"n":length,"min":min(hist),"max":max(hist)}
    running=0
    for amount,count in sorted(hist.items()):
        running+=count
        for name,cut in cutoffs.items():
            if running>=cut and name not in output:output[name]=amount
    return output


def rates_check(stats,name,rate,amount,base):
    low,rem=divmod(rate*base,10000)
    high=low+int(rem>0)
    stats[name+"_nonzero_rate"]+=int(rate>0)
    stats[name+"_nonzero_fee"]+=int(amount>0)
    stats[name+"_not_ceil"]+=int(amount!=high)
    stats[name+"_not_floor"]+=int(amount!=low)
    stats[name+"_neither"]+=int(amount not in (low,high))
    stats[name+"_amount_sum"]+=amount


class Examine:
    def __init__(self):
        self.count=Counter()
        self.shapes=Counter()
        self.instructions=Counter()
        self.rates=Counter()
        self.arithmetic=defaultdict(Counter)
        self.states=defaultdict(Counter)
        self.pools={}
        self.mints=set()
        self.pump=set()
        self.migrated=set()
        self.pool_assets={}
        self.last={}
        self.transition_pools=set()
        self.bad_transition_pools=set()
        self.pool_counts=Counter()
        self.valid_pools=defaultdict(set)
        self.eligible_mints=set()

    def row(self,t,d):
        outcome="failed" if t.failed else "landed"
        self.count[t.venue+"_"+outcome]+=1
        self.count["rows"]+=1
        self.count["null_fee"]+=int(t.fee_lamports is None)
        self.count["negative_fee"]+=int(t.fee_lamports is not None and t.fee_lamports<0)
        self.count["negative_tip"]+=int(t.tip_lamports is not None and t.tip_lamports<0)
        self.count["failed_with_pool"]+=int(t.failed and t.pool is not None)
        self.count["failed_with_tip"]+=int(t.failed and t.tip_lamports is not None)
        self.count["missing_mint"]+=int(t.mint is None)
        self.count["landed_with_null_tip"]+=int(not t.failed and t.tip_lamports is None)
        self.count["migration_outside_landed_pump"]+=int(t.migration_pool is not None and (t.failed or t.venue!="pumpswap"))
        status=eligible(t,d)
        self.shapes[status]+=1
        if d is not None:
            instruction=d.instruction if d.instruction in KNOWN else "other"
            self.instructions[t.venue+"/"+t.side+"/"+instruction]+=1
        if t.venue!="pumpswap" or t.failed:return False
        self.count["pump_pool_missing"]+=int(t.pool is None)
        self.count["pump_migration"]+=int(t.migration_pool is True)
        self.count["pump_route"]+=int(t.multi_hop is True)
        self.count["pump_wsol_base"]+=int(t.pool_base_mint==WSOL_BASE)
        self.count["pump_wsol_quote"]+=int(t.pool_quote_mint==WSOL_BASE)
        self.count["pump_mint_base"]+=int(t.pool_base_mint==t.mint)
        if t.pool is not None:
            self.pump.add(t.pool)
            before=self.pool_assets.setdefault(t.pool,(t.mint,t.pool_base_mint,t.pool_quote_mint,t.migration_pool))
            self.count["pool_identity_conflicts"]+=int(before!=(t.mint,t.pool_base_mint,t.pool_quote_mint,t.migration_pool))
            if t.migration_pool is True:self.migrated.add(t.pool)
        if t.mint is not None:self.mints.add(t.mint)
        if d:
            self.count["pump_missing_exact_amount"]+=int(d.token_amount_exact is None or d.quote_amount_exact is None)
            self.count["pump_missing_exact_reserve"]+=int(None in (d.r1_exact,d.r2_exact,d.r3_exact))
            self.count["pump_above_binary_exact_integer"]+=int(any(v is not None and abs(v)>2**53 for v in (d.r1_exact,d.r2_exact,d.r3_exact)))
        if status!="eligible":
            if self.last.pop(t.pool,None) is not None:self.count["chain_break_on_exclusion"]+=1
            return False
        self.pools[t.pool]=(t.mint,t.pool_quote_mint)
        self.eligible_mints.add(t.mint)
        self.pool_counts[t.pool]+=1
        typ=category(t,d)
        self.valid_pools[typ].add(t.pool)
        self.count["eligible_route"]+=int(t.multi_hop is True)
        self.count["eligible_route_mismatch"]+=int((t.multi_hop is True)!=(d.instruction=="multi_hop_swap"))
        self.count["eligible_mayhem"]+=int(t.mayhem is True)
        self.count["eligible_mayhem_unknown"]+=int(t.mayhem is None)
        self.count["eligible_token_2022"]+=int(t.token_2022 is True)
        self.count["eligible_program_unknown"]+=int(t.token_2022 is None)
        self.count["eligible_above_binary_exact_integer"]+=int(any(abs(v)>2**53 for v in (d.r1_exact,d.r2_exact,d.r3_exact)))
        self.count["eligible_virtual_positive"]+=int(d.r3_exact>0)
        self.count["eligible_virtual_zero"]+=int(d.r3_exact==0)
        self.count["eligible_virtual_negative"]+=int(d.r3_exact<0)
        self.count["eligible_"+t.side]+=1
        self.count["eligible_instruction_"+instruction+"_"+t.side]+=1
        self.transition(t,d)
        self.math(t,d,typ)
        return True

    def transition(self,t,d):
        prev=self.last.pop(t.pool,None)
        if prev is None:return
        self.transition_pools.add(t.pool)
        prior,typ,bs,qt,from_field,from_spend,virtual,mode,extra=prev
        tx="same_transaction" if prior==(t.slot,t.idx) else "other_transaction"
        bd=d.r1_exact-bs
        qd=d.r2_exact-qt
        vr=d.r3_exact-virtual
        if bd or qd or vr:self.bad_transition_pools.add(t.pool)
        for cat in ("all",typ,tx,"mayhem" if mode else "other_mode","residual_one" if extra==1 else "other_residual"):
            perf=self.states[cat]
            perf["pairs"]+=1
            perf["base_mismatch"]+=int(bd!=0)
            perf["quote_mismatch"]+=int(qd!=0)
            perf["virtual_mismatch"]+=int(vr!=0)
            perf["any_mismatch"]+=int(bool(bd or qd or vr))
            perf["quote_difference_plus_one"]+=int(qd==1)
            perf["quote_difference_minus_one"]+=int(qd==-1)
            perf["quote_difference_larger"]+=int(abs(qd)>1)
            perf["field_quote_mismatch"]+=int(d.r2_exact!=from_field)
            perf["actual_spend_quote_mismatch"]+=int(d.r2_exact!=from_spend)
            perf["actual_spend_any_mismatch"]+=int(bool(bd or d.r2_exact!=from_spend or vr))

    def math(self,t,d,typ):
        stats=self.arithmetic[typ]
        stats["events"]+=1
        fields=(d.token_amount_exact,d.quote_amount_exact,d.lp_fee,d.protocol_fee,d.creator_fee,d.cashback,
                d.lp_fee_bps,d.protocol_fee_bps,d.creator_fee_bps,d.cashback_bps,d.quote_with_lp_fee,d.user_quote_amount)
        for k,v in enumerate(fields):
            if v is None:stats["missing_"+("token","quote","lp","protocol","creator","cashback","lp_bps","protocol_bps","creator_bps","cashback_bps","with_lp","user")[k]]+=1
        if typ=="unsupported" or None in fields:
            stats["unverified"]+=1
            return
        a,b,lp,proto,creator,cashback,lr,pr,cr,kr,w,u=fields
        x,y,v=d.r1_exact,d.r2_exact,d.r3_exact
        yv=y+v
        is_buy=t.side=="buy"
        is_in=typ in ("exact_in","route_exact_in")
        direction=1 if is_buy else -1
        if a<=0 or b<=0 or (is_buy and x<=a):
            stats["zero_token"]+=int(a==0)
            stats["zero_quote"]+=int(b==0)
            stats["drained_base"]+=int(is_buy and x<=a)
            stats["unsafe_math"]+=1
            return
        gross=u if is_in else b
        nonlp=proto+creator+cashback
        total=lp+nonlp
        fee_rate=lr+pr+cr+kr
        self.rates[lr,pr,cr,kr]+=1
        stats["checked"]+=1
        stats["gross_quote_sum"]+=gross
        stats["quote_amount_exact_sum"]+=b
        stats["lp_adjusted_sum"]+=w
        stats["user_quote_amount_sum"]+=u
        stats["all_fees_sum"]+=total
        stats["cashback_present"]+=int(cashback>0)
        stats["nonpositive_gross"]+=int(gross<=0)
        stats["nonpositive_user"]+=int(u<=0)
        if gross<=0:return
        for name,rate,amt in (("lp",lr,lp),("protocol",pr,proto),("creator",cr,creator),("cashback",kr,cashback)):
            rates_check(stats,name,rate,amt,gross)
        record_residual(stats,"with_lp",w-(gross+direction*lp))
        if is_in:
            extra=b-(u+total)
            record_residual(stats,"spend_minus_components",extra)
            stats["spend_beyond_publisher_tolerance"]+=int(extra not in (0,1))
            record_residual(stats,"gross_minus_direct_bps_floor",u-b*10000//(10000+fee_rate))
            stats["token_ne_direct_floor"]+=int(a!=x*u//(yv+u))
            stats["token_ne_one_less_floor"]+=int(a!=x*(u-1)//(yv+u-1))
            stats["token_ne_both"]+=int(a not in (x*u//(yv+u),x*(u-1)//(yv+u-1)))
            stats["user_spend_sum"]+=b
            via_spend=b-nonlp
        else:
            extra=0
            record_residual(stats,"user_minus_reported_sum",u-(w+direction*nonlp))
            record_residual(stats,"user_minus_full_calculation",u-(b+direction*total))
            stats["without_cashback_errors"]+=int(u!=w+direction*(proto+creator))
            expected=ceildiv(yv*a,x-a) if is_buy else yv*a//(x+a)
            record_residual(stats,"quote_minus_curve_integer",b-expected)
            stats["user_spend_sum" if is_buy else "user_received_sum"]+=u
            via_spend=(u-nonlp) if is_buy else (u+nonlp)
        self.last[t.pool]=((t.slot,t.idx),typ,x-direction*a,y+direction*gross+lp,
                           y+direction*w,y+direction*via_spend,v,t.mayhem,extra)


def run():
    seal=preflight()
    check(json.loads((FOLDER/"Seal.json").read_bytes())["scope"]==seal,"seal")
    stats=Examine()
    count=Counter()
    networks=defaultdict(lambda:blank(NETWORK_KEYS))
    fee_hist=defaultdict(Counter)
    tip_hist=defaultdict(Counter)
    activity=Counter()
    landed=Counter()
    timing=Counter()
    tx=None
    previous_trade=previous_detail=None
    drows=table_rows("d",Details)
    def next_detail():
        nonlocal previous_detail
        r=next(drows,None)
        if r is not None:
            key=r[:3]
            check(r.venue in ("curve","pumpswap") and None not in key,"detail identity")
            if previous_detail is not None:
                count["detail_duplicate"]+=int(previous_detail==key)
                count["detail_reversed"]+=int(previous_detail>key)
                check(previous_detail<key,"ambiguous or unsorted details")
            previous_detail=key
            count["detail_projection"]+=1
        return r
    detail=next_detail()
    for t in table_rows("t",Trade):
        check(t.venue in ("curve","pumpswap") and t.side in ("buy","sell") and type(t.failed)==bool,"trade schema")
        key=t[1:4]
        check(None not in key and t.ts is not None,"trade identity")
        if previous_trade is not None:
            older_time,older=previous_trade
            count["trade_duplicate"]+=int(older==key)
            count["trade_reversed"]+=int(older>key)
            count["time_reversed"]+=int(older_time>t.ts)
            count["slot_time_conflict"]+=int(older[0]==key[0] and older_time!=t.ts)
            check(older<key,"ambiguous or unsorted trade")
        else:count["projection_first_timestamp"]=t.ts
        previous_trade=t.ts,key
        count["trade_projection"]+=1
        count["projection_last_timestamp"]=t.ts
        while detail is not None and detail[:3]<key:
            count["detail_without_projected_trade"]+=1
            detail=next_detail()
        match=detail if detail and detail[:3]==key else None
        if match:detail=next_detail()
        if not START<=t.ts<END:
            prefix="earlier" if t.ts<START else "later"
            count["trade_"+prefix]+=1
            count["detail_"+prefix]+=int(match is not None)
            continue
        activity[t.ts]+=1
        if not t.failed:landed[t.ts]+=1
        count["slice_rows"]+=1
        count["slice_failed" if t.failed else "slice_landed"]+=1
        if match is not None:
            count["slice_detail_pairs"]+=1
            count["wrong_venue"]+=int(t.venue!=match.venue)
            count["failed_pairs"]+=int(t.failed)
        else:count["landed_unmatched"]+=int(not t.failed)
        if tx is None or tx.key!=key[:2]:
            if tx is not None:tx.finish(networks,fee_hist,tip_hist)
            tx=Group(t)
        ok=stats.row(t,match)
        outcome=tx.add(t,match,ok)
        timing[outcome]+=1
    if tx is not None:tx.finish(networks,fee_hist,tip_hist)
    while detail is not None:
        count["detail_without_projected_trade"]+=1
        detail=next_detail()
    check(count["detail_projection"]==count["detail_without_projected_trade"]+count["slice_detail_pairs"]+count["detail_earlier"]+count["detail_later"],"details")
    check(count["trade_projection"]==count["trade_earlier"]+count["trade_later"]+count["slice_rows"],"slice")
    check(count["slice_rows"]==count["slice_failed"]+count["slice_landed"]==sum(stats.shapes.values())==networks["all"]["rows"],"rows")
    check(sum(v["events"] for v in stats.arithmetic.values())==stats.shapes["eligible"],"eligibility")
    check(sum(v["transactions"] for k,v in networks.items() if k.startswith(("curve_","pumpswap_","mixed_")))==networks["all"]["transactions"],"networks")
    check(sha(encode(fetch(PROJECTION,online=False)))==INPUT,"input changed")
    count["slice_empty_seconds"]=(END-START)-len(activity)
    count["slice_no_landed_seconds"]=(END-START)-len(landed)
    count["empty_seconds_max"]=max((b-a-1 for a,b in zip(sorted(activity),sorted(activity)[1:])),default=0)
    count["first_second_rows"]=activity[START]
    count["last_second_rows"]=activity[END-1]
    count["first_second_landed"]=landed[START]
    count["last_second_landed"]=landed[END-1]
    general=dict(expected_first=iso(START),end_exclusive=iso(END),first=iso(min(activity)),last=iso(max(activity)),
                 landed_first=iso(min(landed)),landed_last=iso(max(landed)),counts=count,ordinals=timing)
    pool_stats=dict(pumpswap_pools=len(stats.pump),pumpswap_mints=len(stats.mints),flagged_pools=len(stats.migrated),
                    eligible_pools=len(stats.pools),eligible_mints=len(stats.eligible_mints),
                    by_kind={k:len(v) for k,v in stats.valid_pools.items()},
                    one_observation=sum(n==1 for n in stats.pool_counts.values()),
                    pool_count_with_transition=len(stats.transition_pools),with_transition_exception=len(stats.bad_transition_pools),
                    most_observations=max(stats.pool_counts.values(),default=0))
    totals=Counter()
    for z in stats.arithmetic.values():totals.update({k:v for k,v in z.items() if not k.endswith(("_max","_min"))})
    receipt=dict(seal=localhash(FOLDER/"Seal.json"),source=seal,coverage=general,row_diagnostics=stats.count,
                 exclusions=stats.shapes,transactions=networks,
                 network_fee_lamport_quantiles={k:quantiles(v) for k,v in fee_hist.items()},
                 known_tip_lamport_quantiles={k:quantiles(v) for k,v in tip_hist.items()},
                 all_landed_instructions=stats.instructions,pools=pool_stats,eligible_by_kind=stats.arithmetic,
                 arithmetic_totals=totals,transition_checks=stats.states,
                 four_rate_sets=len(stats.rates),rates=[dict(lp=k[0],protocol=k[1],creator=k[2],cashback=k[3],observations=n)
                                                      for k,n in stats.rates.most_common()])
    payload=encode(receipt)
    p=FOLDER/"Audit.json"
    if not p.exists():
        with p.open("xb") as f:f.write(payload)
    check(p.read_bytes()==payload,"evidence changed")
    print("Verified",sha(payload),"peak memory bytes",memory())

def main():
    if sys.argv[1:]==["seal"]:
        pins=preflight()
        path=FOLDER/"Seal.json"
        with path.open("xb") as f:f.write(encode(dict(utc=datetime.now(UTC).isoformat(),scope=pins)))
        print(localhash(path),memory())
    elif sys.argv[1:]==["audit"]:run()
    else:raise ValueError("seal or audit")


if __name__=="__main__":main()
