"use strict";

// This page is a frozen example. Every quote, ballot and signal below is invented.
const pipMarketExample = (() => {
  const noon = new Date(2000, 0, 1, 12).getTime() / 1000;
  const groups = [
    ["majors", "Major coins", "ELOVA QUILL VYRA NIMBI ORVEN", "Compare five high-volume examples."],
    ["networks", "Networks", "AUVEN KIMBI VENLO RILO", "Review network activity and depth."],
    ["scaling", "Scaling", "CIRRO YALEN EVOXI", "Look at activity on scaling networks."],
    ["defi", "DeFi", "FIOR VELTO AERIN", "Compare turnover and price movement."],
    ["ai", "AI", "DASEN ALORY HARBO", "Inspect a group of AI project examples."],
    ["infrastructure", "Infrastructure", "MELKI SORRA", "Compare network service projects."],
    ["gaming", "Gaming", "GELVO VEREN UMARI", "Check activity in game economies."],
    ["payments", "Payments", "CAILO WENZI", "Compare payment systems."],
    ["memes", "Memes", "SENRA GIVEL", "Check liquid and thin markets side by side."],
    ["other", "Unclassified", "ISLEN NORRI", "Follow uncategorized prices only."],
    ["stable", "Stablecoins", "LURIE GLOWE", "Track fictional reference units."]
  ];
  const rules = [
    "MARKET_RISK", "LIQUIDITY_DATA", "TURNOVER", "ACTIVITY", "DIRECTION", "RANGE_POSITION",
    "VWAP", "OVEREXTENSION", "BEST_BID", "BEST_ASK", "CHANGE_5M", "CHANGE_15M"
  ];
  const checks = [
    "market volatility", "quote quality", "daily turnover", "trade activity",
    "daily trend", "range position", "volume-weighted price", "distance from the low",
    "buy-side depth", "sell-side depth", "five-minute momentum", "fifteen-minute momentum"
  ];
  let count = 0;
  function market(base, team, tracking) {
    const i = count++;
    const price = [1295.77, 346.81, 83.3556, 13.0868, 2.4212][i] ??
      (team === "stable" ? 1.001 : 1 + (i * 7.81) % 67);
    const pct24 = [3.82, -1.71, 5.26, 1.44, -2.33, 2.04, -0.57, 1.26][i % 8];
    const spread = [0.6, 1.3, 4.8, 0.8, 2.7][i % 5];
    const trail = [0];
    for (let m = 1; m <= 40; m++) {
      const wave = Math.sin(m * 0.56 + i) + Math.cos(m * 2.35 + i) + Math.sin(m * 0.25 - i);
      trail.push(trail[m - 1] + pct24 / 115 + 0.075 * wave);
    }
    const change = m => 100 * ((100 + trail.at(-1)) / (100 + trail[40 - m]) - 1);
    const target = [11, 8, 10, 9, 10, 8, 12, 7][i % 8];
    const veto = i % 8 === 2;
    const votes = tracking ? [] : rules.map((agent, j) => {
      const yes = j < target ? !(veto && j === 0) : veto && j === target;
      const reason = j === 0 && veto ? "Market risk vetoed this signal despite ten yes votes." :
        "The example " + checks[j] + (yes ? " met the team’s rule." : " fell outside the team’s limits.");
      return {agent, vote: yes ? "YES" : "NO", reason};
    });
    const yes = votes.filter(v => v.vote === "YES").length;
    return {base, symbol: base + "/SIM", quote: "SIM", team, price, pct24, spread, trail,
      low: price * 0.94, high: price * 1.08, pct5: change(5), pct15: change(15),
      bid: price * (1 - spread / 20000), ask: price * (1 + spread / 20000),
      volume: Math.round(510000000 / (1 + 0.4 * i) ** 1.7), trades: 68000 - 1700 * i,
      vwap: price * 0.998, min_order: i % 3 ? 2 : 0.5, at: noon, valid_until: noon + 60,
      votes, yes, waiting: 0, passed: yes >= 10 && !veto, vetoes: votes.length && veto ? ["MARKET_RISK"] : []};
  }
  const teams = groups.map(([key, title, names, mission], index) => {
    const tracking = index >= 9;
    const rows = names.split(" ").map(name => market(name, key, tracking));
    const evaluated = rows.flatMap(r => r.votes);
    const blockers = rules.map(rule => [rule, evaluated.filter(v => v.agent === rule && v.vote === "NO").length])
      .filter(([, n]) => n).sort((a, b) => b[1] - a[1]);
    return {key, title, mission, rows, tracking, count: rows.length, evaluated: evaluated.length,
      blockers, marks: {recent: []}, rounds: 1, warm: 0};
  });

  // Earlier, independent signals. A missing bid must stay missing.
  const examples = [0.68, -0.42, 0.09, 0.31, -0.72, 0.54, "missed", "waiting"];
  examples.forEach((move, i) => {
    const team = teams[i];
    const {symbol, price, min_order} = team.rows[1];
    const measured = typeof move === "number";
    const at = noon - (5 + (7 - i) * 25) * 60;
    const bid = measured ? price * (1 + move / 100) : null;
    const change = measured ? 100 * (0.998 * bid / price - 1) : null;
    team.marks.recent.push({symbol, at, minimum: min_order, yes: 10 + i % 3, ask: price, bid, change,
      state: measured ? "measured" : move, mark: measured ? at + 900 : null,
      edge: measured ? change - 0.12 : null});
  });
  return {state: "ready", research: true, trading: false, teams, as_of: noon,
    coins: count, pairs: count, ticket: 1, fresh_for: 60, retry: noon + 60,
    panels: teams.reduce((n, team) => n + team.evaluated, 0)};
})();
