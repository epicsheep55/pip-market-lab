"use strict";
// One cent, then three percentage operations in basis points. No intermediate rounding.
const BP = 10000n, CENT = BP ** 3n, USD = 100n * CENT;
function decimal(n) {
  const a = n < 0n ? -n : n;
  const tail = (a % USD).toString().padStart(14,"0").replace(/0+$/,"");
  return (n < 0n ? "-" : "") + (a / USD).toString() + (tail ? "." + tail : "");
}
function field(key, value) {
  const bad = message => {
    const error = new RangeError(message);
    error.field = key;
    throw error;
  };
  if (typeof value !== "string") bad("Enter a number.");
  if (key === "stop") {
    if (value === "none") return 13;
    if (!/^(?:[1-9]|1[0-2])$/.test(value)) bad("Choose a stop month or all payments.");
    return Number(value);
  }
  if (key === "delay") {
    if (!/^(?:[0-9]|1[0-2])$/.test(value)) bad("Choose a delay of 0 to 12 months.");
    return Number(value);
  }
  if (!/^(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,2})?$/.test(value))
    bad("Enter up to 9 digits and 2 decimals, without commas.");
  const [whole, part = ""] = value.split(".");
  const amount = BigInt(whole) * 100n + BigInt(part.padEnd(2,"0"));
  if ((key === "principal" || key === "cap") && amount === 0n)
    bad("Enter a dollar amount above zero.");
  if ((key === "pool" || key === "share") && amount > BP)
    bad("Use 0 to 100 percent.");
  if ((key === "entry" || key === "collect") && amount >= BP)
    bad("A fee must be below 100 percent.");
  return amount;
}
function calculate(input) {
  const keys = ["sales","pool","share","principal","entry","collect","cap","delay","stop"];
  if (!input || typeof input !== "object" || Array.isArray(input) ||
      Reflect.ownKeys(input).length !== keys.length || keys.some(k => !Object.hasOwn(input,k)))
    throw new TypeError("Use exactly the nine example fields.");
  const [sales,pool,share,principal,entry,collect,cap,delay,stop] =
    keys.map(key => field(key, input[key]));
  const group = sales * CENT * pool / BP;
  const individual = group * share / BP;
  const entryFee = principal * CENT * entry / BP;
  const outlay = principal * CENT + entryFee;
  const take = (a,b) => a < b ? a : b;
  let gross = 0n, cash = 0n, breakEven = null, count = 0;
  const series = [], monthly = [];
  for (let month = 1; month <= 12; month++) {
    const grossPayment = month > delay && month < stop ?
      take(individual, cap * CENT - gross) : 0n;
    const receipt = grossPayment * (BP - collect) / BP;
    gross += grossPayment;
    cash += receipt;
    if (receipt > 0n) count++;
    if (cash >= outlay && breakEven === null) breakEven = month;
    monthly.push(decimal(receipt));
    series.push(decimal(cash));
  }
  const values = {group, individual, entryFee, outlay, gross, cash, capital:principal * CENT,
    recovered:take(cash, principal * CENT), profit:cash - take(cash, outlay),
    gap:outlay - take(cash, outlay), net:cash - outlay, fee:gross - cash,
    capLeft:cap * CENT - gross, capCash:cap * CENT * (BP - collect) / BP,
    paidMonth:individual * (BP - collect) / BP,
    salesPct:pool * share * USD / 1000000n};
  const amounts = Object.fromEntries(Object.entries(values).map(([k,v]) => [k,decimal(v)]));
  return {...amounts, breakEven, series, monthly, count};
}
