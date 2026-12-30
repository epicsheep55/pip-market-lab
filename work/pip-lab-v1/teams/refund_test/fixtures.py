"""Invented USD, micro-USDC and lamport ledgers only. No program or chain calls."""
from decimal import Decimal as D, ROUND_CEILING, getcontext
from pathlib import Path
import csv
import io
import json
import sys

HERE = Path(__file__).resolve().parent
getcontext().prec = 48
SOL, MICRO, LAMPORTS = D("61.29"), 10**6, 10**9
FEE, CLASSIC, NEWER = 50_000, 754_475, 767_350
PRINCIPAL, GROSS = 620_000, 635_000


def usd(micro=0, lamports=0):
    return D(micro)/MICRO + D(lamports)*SOL/LAMPORTS


def fixed(value):
    return format(value,"f") if isinstance(value,D) else value


def ceil(value):
    return int(value.to_integral_value(rounding=ROUND_CEILING))


def opening(name, deposit):
    basis = usd(PRINCIPAL,FEE+deposit)
    stop = basis * D(".85")
    max_net = usd(PRINCIPAL)*D(".97") - usd(0,FEE)
    strict = int((stop+usd(0,FEE))*MICRO)+1
    tier = ceil((basis*D(".60")+usd(0,FEE))*MICRO)
    assert usd(strict-1,-FEE) <= stop < usd(strict,-FEE)
    assert usd(tier-1,-FEE) < basis*D(".6") <= usd(tier,-FEE)
    return dict(setup=name, deposit_lamports=deposit, basis=basis, stop=stop,
                first_tier_mark=basis*D("1.2"), min_first_half_micro=tier,
                min_entry_mark_micro=strict, max_net_entry_mark=max_net,
                cost_within_cap=basis<=D(".80"), optimistic_85_pass=max_net>stop,
                initial_equity_if_mark_at_principal=8-basis+usd(PRINCIPAL),
                break_even_sale_micro=ceil((basis+usd(0,FEE))*MICRO))


class Sheet:
    """Amounts relative to the initial $8. Values are accounting sensitivities."""
    def __init__(self, name):
        self.name=name
        self.micro=self.native=self.managed_native=self.held=self.raw=0
        self.original=8
        self.realized=self.external=self.basis=D(0)
        self.events=[]
        self.settled=True
        self.uncertain=False
        self.ids=set()
        self.new_accounts={}
        self.last_pnl=None

    def note(self, kind, delta_usdc=0, delta_sol=0, pnl=None, **fields):
        self.last_pnl=pnl
        self.events.append(dict(kind=kind, usdc_change=delta_usdc, lamport_change=delta_sol,
            raw_after=self.raw, remaining_basis=self.basis*self.raw/self.original,
            gross_usdc_change=self.micro, managed_native_change=self.managed_native,
            held_deposits=self.held, booked_pnl=pnl, booked_total=self.realized, **fields))

    def trade_movement(self, micro, native):
        self.micro += micro
        self.native += native
        self.managed_native += native

    def entry(self, accounts):
        assert not self.raw and self.settled and not self.uncertain
        assert not (accounts.keys() & self.new_accounts.keys())
        self.new_accounts.update(accounts)
        deposit=sum(accounts.values())
        self.held+=deposit
        self.trade_movement(-PRINCIPAL,-FEE-deposit)
        self.raw=self.original
        self.basis=usd(PRINCIPAL,FEE+deposit)
        self.note("purchase",-PRINCIPAL,-FEE-deposit,deposit=deposit)

    def portion(self, quantity, micro):
        assert 0 < quantity <= self.raw and not self.uncertain
        self.trade_movement(micro,-FEE)
        self.raw-=quantity
        pnl=usd(micro,-FEE)-self.basis*quantity/self.original
        self.realized+=pnl
        self.note("partial" if self.raw else "final",micro,-FEE,pnl)

    def missing(self, kind):
        self.uncertain=True
        self.settled=False
        self.note(kind,None,None)

    def failure(self):
        assert self.raw
        self.trade_movement(0,-FEE)
        self.realized-=usd(0,FEE)
        self.note("failed_sale",0,-FEE,-usd(0,FEE))

    def external_record(self, account, recipient, observation):
        # An invented after-the-fact observation. Never constructs an instruction.
        assert not self.raw and not self.uncertain
        if observation in self.ids:
            return False
        self.ids.add(observation)
        paid=self.new_accounts.pop(account)
        self.held-=paid
        delta=(paid if recipient=="same" else 0)-FEE
        self.native+=delta
        # Mimic a funded book on a later refresh. Positive outside flows stay out.
        cut=max(0,self.managed_native-self.native)
        self.external+=usd(0,cut)
        self.managed_native=min(self.managed_native,self.native)
        self.note("outside_"+recipient,0,delta,recipient=recipient,
                  paid_to_selected_recipient=paid,externally_debited=cut)
        return True

    def result(self):
        assert sum(self.new_accounts.values())==self.held
        managed_cash=usd(self.micro,self.managed_native)
        payer_cash=usd(self.micro,self.native)
        remaining=self.basis*self.raw/self.original
        assert self.realized-remaining==managed_cash+self.external
        assert payer_cash >= managed_cash
        return dict(case=self.name, status=("unresolved" if self.uncertain else
                                            "open" if self.raw else "settled"),
                    last_confirmed_usdc_delta=self.micro, last_confirmed_raw=self.raw,
                    booked_realized_to_date=self.realized, remaining_basis=remaining,
                    last_confirmed_setup_lamports=self.held, external_debits_usd=self.external,
                    payer_liquid_delta=payer_cash if self.settled else None,
                    managed_liquid_delta=managed_cash if self.settled else None,
                    managed_flat_equity=8+managed_cash if self.settled and not self.raw else None,
                    gross_sales_usdc_micro=sum(e["usdc_change"] for e in self.events
                                               if e["kind"] in ("partial","final")),
                    events=self.events)


def scenarios():
    cases=[]
    def record(s):
        cases.append(s.result())
    classic={"target":CLASSIC}
    mixed={"target":NEWER,"bridge":CLASSIC}
    for name, accounts in (("existing",{}),("new",classic),("mixed",mixed)):
        s=Sheet(name)
        s.entry(accounts)
        s.portion(8,GROSS)
        record(s)
    for name,accounts,chosen,recipient in (
            ("external_owner",classic,"target","same"),
            ("external_other",classic,"target","other"),
            ("mixed_target_only",mixed,"target","same"),
            ("mixed_bridge_only",mixed,"bridge","same")):
        s=Sheet(name)
        s.entry(accounts)
        s.portion(8,GROSS)
        assert s.external_record(chosen,recipient,1)
        before=s.result()
        assert not s.external_record(chosen,recipient,1)
        assert before==s.result()
        record(s)
    for name,outside,second in (("repeat_reuse",False,{}),("repeat_recreate",True,classic)):
        s=Sheet(name)
        s.entry(classic)
        s.portion(8,GROSS)
        if outside:
            s.external_record("target","same",1)
        s.entry(second)
        s.portion(8,GROSS)
        record(s)
    for name,first,second in (("partial_open",310_000,None),("partial_final",310_000,325_000),
                              ("supplement",410_000,225_000)):
        s=Sheet(name)
        s.entry(classic)
        s.portion(4,first)
        if second:
            s.portion(4,second)
        record(s)
    for name in ("missing_sale","failed_sale","missing_close","missing_remainder"):
        s=Sheet(name)
        s.entry(classic)
        if name=="missing_close":
            s.portion(8,GROSS)
        elif name=="missing_remainder":
            s.portion(4,310_000)
        if name=="failed_sale":
            s.failure()
        else:
            s.missing(name)
        record(s)
    return cases


def native_checks():
    # Isolate scalar conditions. A match here never establishes a transaction.
    rows=[]
    for name,credit,new_charge,prepared,final,closed in (
        ("normal",0,0,0,True,False),
        ("full_owner",CLASSIC,0,0,True,True),
        ("small_credit",25_000,0,0,True,True),
        ("exact_fee_credit",FEE,0,0,True,True),
        ("one_over_lot",CLASSIC+1,0,0,True,True),
        ("not_final",CLASSIC,0,0,False,True),
        ("elsewhere",0,0,0,True,True),
        ("offset",CLASSIC,CLASSIC,0,True,True),
        ("offset_with_prepared_new",CLASSIC,CLASSIC,CLASSIC,True,True),
        ("new_at_exit",0,CLASSIC,CLASSIC,False,False)):
        delta=credit-new_charge-FEE
        inferred=-delta-FEE
        delta_match=(delta == -prepared-FEE)
        rent_check=(inferred>=0 or (final and -inferred<=CLASSIC))
        rows.append(dict(case=name,credit=credit,other_debit=new_charge,prepared=prepared,
            native_delta=delta,inferred_rent=inferred,final_units=final,
            matches_reserved_delta=delta_match,passes_book_rent_clause=rent_check,
            hypothetical_close=closed,close_supported=False))
    return rows


def trigger_examples():
    basis=usd(PRINCIPAL,CLASSIC+FEE)
    rows=[]
    prior=None
    for name,raw,gross in (("full",8,GROSS),("first_partial",8,310_000),
                           ("supp_first",8,410_000),("supp_last",4,225_000)):
        selling=8 if name=="full" else 4
        mark=usd(gross)*raw/selling
        tier=0 if raw==8 else 1
        minimum=(gross*9925+9999)//10000
        cost=basis*raw/8
        trigger=("stop" if mark<=cost*D(".85") else
                 "trail" if tier and mark/raw <= prior*D(".9") else
                 "tier_1" if not tier and mark>=cost*D("1.2") else
                 "tier_2" if tier==1 and mark>=cost*D("1.4") else "none")
        units=raw if trigger in ("stop","trail") else max(1,raw//2)
        check_profit=(usd(minimum,-FEE)>=basis*selling/8*D("1.2"))
        passes=(trigger in ("stop","trail") or (trigger=="tier_1" and check_profit)) and units==selling
        if name=="supp_first":
            prior=mark/raw
        rows.append(dict(case=name,raw_before=raw,sold=selling,gross_micro=gross,mark=mark,
                    minimum_micro=minimum,trigger=trigger,isolated_trigger_and_net_pass=passes))
    return rows


def details():
    cases=scenarios()
    amount=usd(0,CLASSIC-FEE)
    excluded=ceil(amount*MICRO)
    gas_change=amount-usd(excluded)
    assert -usd(1) < gas_change <= 0
    return dict(
        assumptions=dict(mark_usd=SOL, micro_usdc_per_dollar=MICRO, lamports_per_sol=LAMPORTS,
            fee_per_event=FEE, setup_165=CLASSIC, setup_170=NEWER, buy_micro=PRINCIPAL,
            sale_micro=GROSS, initial_units=8, initial_usd=8, submit_capability=False),
        comparison=dict(no_position_cash_delta=0, same_hold_marked_at_gross_net=usd(GROSS-PRINCIPAL,-FEE-CLASSIC),
            same_hold_realized=0, trade_before_setup=usd(GROSS-PRINCIPAL,-2*FEE),
            outside_owner_credit=amount, optional_gas_retired_micro=excluded, optional_budget_change=gas_change),
        opening=[opening(n,r) for n,r in (("existing",0),("classic",CLASSIC),("mixed",NEWER+CLASSIC))],
        scenarios=cases, native=native_checks(), trigger=trigger_examples(),
        observations=0, actual_orders=0, verified_real_refunds=0)


def table(rows):
    out=io.StringIO(newline="")
    keys=[k for k in rows[0] if k!="events"]
    writer=csv.DictWriter(out,fieldnames=keys,lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k:fixed(row[k]) for k in keys})
    return out.getvalue().encode()


if __name__=="__main__":
    if not __debug__ or sys.version_info[:2]!=(3,12):
        raise SystemExit("Use Python 3.12 with assertions")
    data=details()
    output={key+".csv":table(data[key]) for key in ("opening","scenarios","native","trigger")}
    output["proof.json"]=(json.dumps(data,indent=2,sort_keys=True,default=fixed)+"\n").encode()
    for name,blob in output.items():
        path=HERE/name
        if sys.argv[1:]==["--write"] and not path.exists():
            with path.open("xb") as f:
                f.write(blob)
        assert path.read_bytes()==blob, name
    print("Verified 16 scenarios, 10 native-movement checks, 4 trigger and 3 entry examples.")
