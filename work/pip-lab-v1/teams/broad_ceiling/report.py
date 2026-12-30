"""Public, aggregate-only report. No raw price, name, symbol, slug or ID fields."""
ATTR = "Data provided by [CoinLore](https://www.coinlore.com/)"
LABELS = {"core":"Narrow", "matched":"Wide at K", "broad":"Wide at L"}
METHODS = {"ranked":"Original ranking", "uniform":"Uniform expectation",
           "forced":"Perfect ranking, fixed count", "cash":"Perfect ranking, cash allowed"}


def display(x):
    return "—" if x is None else str(x)


def money(x):
    if x is None:
        return "—"
    return ("−$"+x[1:]) if x.startswith("-") else "$"+x


def row(*values):
    return "| " + " | ".join(display(v) for v in values) + " |"


def counts(c):
    return f"{c['eligible_priced']}/{c['eligible']}" if c["eligible"] is not None else "—"


def result_line(data):
    if data["full_calendar"] is None:
        return ("**The full-day ceiling is unknown.** At least one scheduled pair lacks a usable "
                "endpoint or an eligible exit. Only common fully measured pairs enter the subtotal.")
    s = data["full_calendar"]["50"]
    if not s["active_pairs"]:
        return ("**There was no active same-count trial.** The narrow screen had no qualifying "
                "positions. Additional wide entries measure a change in exposure.")
    amt = money(s["breadth"]["forced"]["same_count"])
    if amt == "$0.000000" and s["positive_forced_room"]:
        amt = "a positive amount below $0.000001"
    prefix = (f"**The extra names added {amt} with perfect foresight at 50 bp per side.**"
              if s["positive_forced_room"] else
              "**At 50 bp per side, even perfect foresight found no gain from the extra choices.**")
    ranked = s["outcomes"]["matched"]["ranked"]
    narrow = s["outcomes"]["core"]["ranked"]
    uniform = s["outcomes"]["matched"]["uniform"]
    missed = [label for name,label in (("cash","cash"),("narrow","the narrow ranking"),
                                        ("uniform","uniform choice"))
              if not s["ranked_controls"][name]]
    joint = ("The wide ranking beat cash, narrow and its uniform control at the same count."
             if not missed else "The wide ranking did not exceed " + " or ".join(missed) + ".")
    return (f"{prefix} With the same {ranked['tickets']} tickets, the original ranking returned "
            f"{money(ranked['net'])} net in the wide search and {money(narrow['net'])} in the "
            f"narrow one. Uniform choice in the wide search averaged {money(uniform['net'])}. {joint}")


def render(data, receipt):
    lines = [
        "# PIP-290 · What did the wider search add?",
        "", ATTR, "",
        "29 December 2026 UTC · [Precommitted method](Protocol.md) · "
        "[Independent calculation](independent/Review.md) · [Aggregate evidence](Evidence.json)",
        "", result_line(data), "",
        "**This is one day of reference prices.** The perfect choices require the next visit's "
        "prices in advance. They cannot be used as a forecast. The comparison cannot establish "
        "a $4,000 monthly gain on $40,000, or whether even the $8 pilot could trade.",
        "",
        "Each alternative uses the same five $620 slots within one $3,100 sleeve. K is the number "
        "the narrow screen could fill, capped at five. L is the number the wide screen could fill, "
        "also capped at five. All unused money stays in cash at $0 change. A fresh two-sided "
        "charge applies every interval, including repeat names. Each ticket holds its original "
        "units until the next visit. Gross and net changes sum fixed positions without compounding.",
        "",
        "## Scheduled comparisons",
        "",
        f"Complete or idle across all choices · **{data['complete_pairs']} of {data['pairs']} "
        "adjacent pairs**. Coverage shows usable exits over entry qualifiers. "
        "An em dash means unavailable. A missing visit removes each touching interval.",
        "",
        row("UTC","Narrow","Wide","K","L","New names","Shared ranked at K","Wide status","Exit problems"),
        row("---","---:","---:","---:","---:","---:","---:","---","---"),
    ]
    for interval in data["periods"]:
        core, broad = (interval["cases"][k] for k in ("core","broad"))
        problems = ", ".join(f"{k} {v}" for k,v in sorted(broad["outcomes"].items())
                             if k != "matched")
        if not interval["opening"]:
            problems = "opening unavailable"
        elif not interval["closing"]:
            problems = "exit visit unavailable"
        lines.append(row(interval["pair"], counts(core), counts(broad), core["chosen"],
                         broad["chosen"], interval["extra_candidates"], interval["ranked_overlap_at_k"],
                         broad["state"], problems or "none"))
    lines += [
        "", "### Original ranked selections, even when another name lacks an exit", "",
        "Each row uses its own fully priced or idle ranked periods. These subsets can differ. "
        "The common comparisons below use only shared periods with every eligible exit.",
        "",
        row("Selection","Known pairs","20 bp subset","50 bp subset","20 bp full","50 bp full"),
        row("---","---:","---:","---:","---:","---:"),
    ]
    for key, label in LABELS.items():
        s = data["ranked_only"][key]
        lines.append(row(label, s["pairs"], *(money((s["priced_subset"][b] or {}).get("net"))
                                                for b in ("20","50")),
                         *(money(s["full_net"][b]) for b in ("20","50"))))
    if any(f["cases"]["broad"]["state"] == "incomplete" for f in data["periods"]):
        lines += [
            "", "### Incomplete wide comparisons", "",
            "The following cash-allowed figures only use matched, positive contributors among "
            "the observed names up to L. These are excluded from all ceilings and totals. "
            "Unobserved names could change the optimum.",
            "", row("UTC","20 bp observed subset","50 bp observed subset"),
            row("---","---:","---:"),
        ]
        for f in data["periods"]:
            c = f["cases"]["broad"]
            if c["state"] == "incomplete":
                lines.append(row(f["pair"], *(money(c["fees"][b]["observed_subset_only"])
                                              for b in ("20","50"))))
    for b in ("50","20"):
        section = data["common_complete"][b]
        if not section:
            continue
        scope = "full calendar" if data["full_calendar"] else "complete subset only"
        lines += [
            "", f"## {b} bp per side · {scope}", "",
            f"Active same-count comparisons · **{section['active_pairs']} of {section['pairs']}**. "
            "The first difference changes only the eligible set. The second allows the remaining "
            "wide slots to be filled. All differences use exact values before rounding. "
            "Compulsory entries can lose money even with perfect ranking.",
            "",
            row("Choice","Wide at K − narrow","Wide at L − wide at K","Wide at L − narrow"),
            row("---","---:","---:","---:"),
        ]
        for m, label in METHODS.items():
            comp = section["breadth"][m]
            lines.append(row(label, *(money(comp[k]) for k in ("same_count","extra_slots","overall"))))
        lines += [
            "", "### Which names cleared costs?", "",
            "Counts include each eligible name at each opening, whether selected or passed over. "
            "The wide set includes the narrow set. Repeated appearances are consecutive or later "
            "observations with the same ID, symbol and slug.",
            "",
            row("Set","Appearances","Distinct IDs","Repeats","Profitable","Flat","Losing"),
            row("---","---:","---:","---:","---:","---:","---:"),
        ]
        for key,label in (("core","Narrow"),("broad","Wide")):
            counts_id = section["outcomes"][key]["eligible_identity"]
            results = section["outcomes"][key]["eligible_after_cost"]
            lines.append(row(label,counts_id["appearances"],counts_id["unique_ids"],
                             counts_id["repeated_triples"],results["positive"],results["zero"],
                             results["negative"]))
        lines += [
            "", "### Ticket results", "",
            "Uniform is the exact mean across equally likely distinct baskets of the stated count. "
            "Cash allowed skips all zero or losing choices. The break-even charge holds each "
            "basket fixed and gives basis points per side. A negative threshold requires a rebate. "
            "Removal takes out all appearances of the largest positive aggregate ID without replacement.",
            "",
            row("Set","Choice","Tickets","Gross","Net","Break-even bp","Net after removal"),
            row("---","---","---:","---:","---:","---:","---:"),
        ]
        for key, label in LABELS.items():
            for m, method in METHODS.items():
                entry = section["outcomes"][key][m]
                leave = entry["concentration"]
                left = (money(leave["after_removal"]) if leave and leave["contributor_removed"]
                        else "none positive" if leave else "n/a")
                lines.append(row(label, method, entry["tickets"], money(entry["gross"]),
                                 money(entry["net"]),entry["break_even_bp"],left))
        lines += [
            "", "### Selection and cash", "",
            "Perfect ranking minus the original ranking isolates the gain from choosing better "
            "names at the fixed count. Permitting cash then removes losses. All three gaps are "
            "measured on the same slots.",
            "",
            row("Set","Ranked − uniform","Perfect − ranked","Skipping losses","Total gap"),
            row("---","---:","---:","---:","---:"),
        ]
        for key, label in LABELS.items():
            gap = section["outcomes"][key]["gaps"]
            lines.append(row(label, *(money(gap[k]) for k in ("ranked_minus_uniform","forced_minus_ranked",
                                                              "cash_minus_forced","cash_minus_ranked"))))
        lines += [
            "", "### Identity and concentration", "",
            "New choices count name-periods outside the original ranking. The outside-100 range "
            "covers all equally good tied choices. Repeated names and observations from the same "
            "visit are dependent. The removal below is a sensitivity and can change ticket counts.",
            "",
            row("Set","Perfect choice","Shared with ranked","New choices","Skipped","Distinct IDs",
                "Outside 100","Tied range","Cutoff ties"),
            row("---","---","---:","---:","---:","---:","---:","---:","---:"),
        ]
        for key, label in LABELS.items():
            for m in ("forced","cash"):
                entry = section["outcomes"][key][m]
                lo, hi = entry["outside_range"]
                lines.append(row(label,"Fixed count" if m == "forced" else "Cash allowed",
                                 entry["shared_with_ranked"], entry["new_vs_ranked"], entry["skipped"],
                                 entry["identity"]["unique_ids"], entry["outside_100"],
                                 f"{lo}–{hi}",entry["cutoff_tie_pairs"]))
        lines += ["", row("Same-count choice","Shared across sets","Largest positive difference",
                          "Difference after removal"), row("---","---:","---:","---:")]
        for m in ("ranked","forced","cash"):
            comp = section["breadth"][m]
            stress = comp["fixed_concentration"]
            lines.append(row(METHODS[m], comp["shared_at_k"], money(stress["largest_positive"]),
                             money(stress["after_removal"])))
    primary = (data["full_calendar"] or {}).get("50")
    if not primary:
        next_step = "The next test needs a new protocol that improves missing-exit coverage."
    elif not primary["active_pairs"]:
        next_step = "The next test needs periods with qualifying narrow entries."
    elif primary["positive_forced_room"]:
        next_step = ("A useful next test would freeze a selection rule before new observations "
                     "and check size-matched entry and exit evidence after costs.")
    else:
        next_step = ("This sample weakens the case for changing selection alone at higher costs. "
                     "A different screen or horizon would require a separate prospective test.")
    lines += [
        "", "## What follows", "", next_step, "",
        "The calculations matched the independent reconstruction on every scheduled pair. "
        "A page sync time cannot confirm the exact time of a coin price, and repeated scans "
        "cannot refresh it. Access, executable depth, taxes, spread, price impact and settlement "
        "remain unverified. No orders or changes of authority follow.",
        "", f"Method seal SHA-256 \u0060{receipt['seal']}\u0060  ",
        f"PIP-236 final SHA-256 \u0060{receipt['final']}\u0060", "",
    ]
    return "\n".join(lines)
