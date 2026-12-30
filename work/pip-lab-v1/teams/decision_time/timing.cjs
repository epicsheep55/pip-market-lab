// Pure audit for invented, single-final-vote packets. Never imports a scanner.
"use strict";
const roles = Object.freeze(["WHALE_TRACKER","DEV_WATCHER","RUG_GUARD","X_SENTIMENT",
    "VOLUME_ANALYST","LIQUIDITY_WARDEN","TG_SCANNER","MIGRATION",
    "POSITION_SIZER","SNIPER_EXEC","EXIT_MANAGER","MACRO_CHIEF"]);
const veto = Object.freeze(["RUG_GUARD", "MACRO_CHIEF"]);
const mandatory = Object.freeze([...veto,"MIGRATION","LIQUIDITY_WARDEN","SNIPER_EXEC",
    "POSITION_SIZER","EXIT_MANAGER","DEV_WATCHER"]);
const integer = n => Number.isSafeInteger(n) && n >= 0;
const record = x => x !== null && typeof x === "object" && !Array.isArray(x) &&
    Object.getPrototypeOf(x)===Object.prototype;
const exact = (x,keys) => record(x) && Object.keys(x).length===keys.length &&
    keys.every(k=>Object.hasOwn(x,k));
const identity = ["policy","cycle","candidate","run","clock"];
const stamp = x => exact(x,["tick","seq"]) && integer(x.tick) && integer(x.seq);
const unknown = reason => ({tenth:"unverifiable", full:"unverifiable", reason});

function audit(d) {
    if (!exact(d,[...identity,"reference","faults","cutoff","ballots"]) ||
        d.policy !== "strength-pool-v1" || d.reference !== false ||
        d.faults !== 0 || !integer(d.cycle) || !d.cycle || !stamp(d.cutoff) ||
        !["run","candidate","clock"].every(k => typeof d[k] === "string" && d[k].length > 0 &&
            d[k].length<=96 && d[k].trim()===d[k]))
        return unknown("decision");
    if (!Array.isArray(d.ballots) || d.ballots.length !== roles.length) return unknown("incomplete");
    const seen = new Set();
    for (const v of d.ballots) {
        if (!exact(v,[...identity,"role","vote","received"]) || !identity.every(k => v[k] === d[k]))
            return unknown("mixed");
        if (!roles.includes(v.role) || seen.has(v.role) || !["YES","NO"].includes(v.vote))
            return unknown("role_or_vote");
        if (!stamp(v.received)) return unknown("arrival");
        seen.add(v.role);
    }
    // Clock ties are meaningful only with a consistent sequence on the collecting process.
    const timeline = [d.cutoff, ...d.ballots.map(v=>v.received)].sort((x,y)=>x.seq-y.seq);
    for (let i=1; i<timeline.length; i++)
        if (timeline[i].seq === timeline[i-1].seq || timeline[i].tick < timeline[i-1].tick)
            return unknown("ambiguous_clock");
    const yes = d.ballots.filter(v=>v.vote === "YES").sort((a,b)=>a.received.seq-b.received.seq);
    const all = new Set(yes.map(v=>v.role));
    const before = v => v.received.seq < d.cutoff.seq;
    const timely = d.ballots.every(before);
    const risks = veto.every(k=>all.has(k));
    const required = mandatory.every(k=>all.has(k));
    return {
        count: yes.length, on_time_yes: yes.filter(before).length,
        tenth: yes.length < 10 ? "not_reached" : before(yes[9]) ? "on_time" : "late",
        both_vetoes: risks, all_mandatory: required, complete_on_time: timely,
        full: !timely ? "incomplete_at_cutoff" : !risks ? "veto" : !required ? "mandatory" :
            yes.length < 10 ? "below_ten" : "pattern_only"
    };
}
module.exports = {audit, roles, veto, mandatory};
