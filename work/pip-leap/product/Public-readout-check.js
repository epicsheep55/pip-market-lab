// Pure checker. Pass the HTML source already in memory to auditReadout.
function auditReadout(html) {
  "use strict";
  // All cases use literal public aggregates or synthetic figures. No file reads or requests.
  const required = [
    "0 of 6,837 observations fit the $0.82 limit", "At assumed dollar parity",
    "0.2353 percentage points below cash", "0.1749 percentage points below cash",
    "14 starts</dt><dd>52 public flags", "10 starts</dt><dd>37 public flags",
    "Five-minute flag result", "Average loss of 0.0957%", "modeled gain of 0.0131%",
    "10 starts</dt><dd>38 of 38 paired", "6 starts</dt><dd>22 of 22 paired",
    "Both studies weight starts equally", "includes earlier observations",
    "14 starts, leaders minus cash</dt><dd>−0.2353274815 pp",
    "10 starts, leaders minus cash</dt><dd>−0.1748664110 pp",
    "Five minutes · 10 starts</dt><dd>−0.0956751223%",
    "Five minutes · 6 starts</dt><dd>+0.0131115955%",
    "14 starts · 6,837 observations</h3><dl><div><dt>One-unit minimum</dt><dd>401</dd></div><div><dt>Five-unit minimum</dt><dd>6,436",
    "10 starts · 4,858 observations</h3><dl><div><dt>One-unit minimum</dt><dd>286</dd></div><div><dt>Five-unit minimum</dt><dd>4,572",
    "exceeded the example limit by $0.18", "exceeded it by $4.18",
    "1a and 1b each had seven records", "unknown rent amount", "0 of 18 phases marked",
    "Resale price unavailable.", "filled amounts and realized returns remain unverified",
    "default-src 'none'", "lang=\"en\"", "viewport", "summary:focus-visible", "@media print"
  ];
  function accepts(s) {
    return required.every(part => s.includes(part)) &&
      !/https?:|url\(|@import|\b(?:src|href|action)=|<(?:script|a|button|iframe|input|form|img|object|link)\b/i.test(s);
  }
  let checks = 0;
  function assert(condition, label) {
    if (!condition) throw Error(label);
    checks++;
  }
  assert(accepts(html), "public content");
  for (const part of required) assert(!accepts(html.split(part).join("omitted")), "disclosure");
  for (const tag of ["script","input","form","button","iframe","link"]) {
    assert(!accepts(html + "<" + tag + ">"), "static surface");
  }
  assert(401 + 6436 === 6837 && 286 + 4572 === 4858, "minimum totals");
  assert(6837 - 4858 === 1979 && 52 - 37 === 15 && 38 - 22 === 16, "changes in counts");
  assert(-2353274815 + 1748664110 === -604610705, "public ten-decimal gap change");
  assert(-956751223 - 131115955 === -1087867178, "flag ten-decimal gap change");
  // Gross changes are in basis points. Results are in millionths of one percentage point.
  const net = grossBp => 9980 * grossBp - 200000;
  const fixedPair = (x,y) => (net(x) + net(y)) / 2;
  assert(fixedPair(100,50) === 548500, "positive, size still blocked");
  assert(fixedPair(10,0) === -150100, "negative even with full foresight");
  assert(fixedPair(20,0) === -100200, "multiply gross proceeds only once");
  assert(fixedPair(100,-200) === -699000 && fixedPair(400,-200) === 798000, "unmeasured option can reverse the bound");
  assert(fixedPair(50,0) === 49500, "positive witness can survive a missing alternative");
  // A missing connector removes all three illustrative comparisons, not the direct observations.
  function comparable(direct, first, connector) {
    return direct.reduce((n, d, i) => n + Number(d && first[i] && connector === true), 0);
  }
  const three = [true,true,true];
  assert(comparable(three,three,null) === 0 && comparable(three,three,true) === 3, "network state support");
  assert(comparable([true,false,true],three,true) === 2, "unique missing leg");
  return {checks, requiredPhrases: required.length};
}
