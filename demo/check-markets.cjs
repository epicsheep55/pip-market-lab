// Run with Node.js, no package install. Only read the checked-in fictional example.
"use strict";
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const vm = require("node:vm");
const read = path => readFileSync(join(__dirname, path), "utf8");
const fixture = read("markets-fixture.js");
const renderer = new vm.Script(read("../outputs/crypto_consensus/dashboard/web/markets.js"));
const html = read("markets.html");
assert.ok(html.includes("data-pip-preview") && html.includes("connect-src 'none'"));
assert.ok(html.indexOf("markets-fixture.js") > 0 &&
    html.indexOf("markets-fixture.js") < html.indexOf("web/markets.js"));
const data = vm.runInNewContext(fixture + "\npipMarketExample;", {}, {timeout: 2000});
assert.equal(data.trading, false);
assert.equal(data.research, true);
assert.equal(data.teams.length, 11);
const assets = data.teams.flatMap(t => t.rows);
assert.equal(assets.length, 31);
assert.equal(new Set(assets.map(r => r.base)).size, assets.length);
assert.equal(assets.flatMap(r => r.votes).length, 324);
for (const asset of assets) {
  const votes = asset.votes;
  const yes = votes.filter(v => v.vote === "YES").length;
  const required = ["MARKET_RISK", "LIQUIDITY_DATA"];
  assert.equal(asset.yes, yes);
  assert.equal(asset.passed, votes.length === 12 && yes >= 10 &&
    required.every(name => votes.some(v => v.agent === name && v.vote === "YES")));
}
assert.equal(assets.filter(r => r.passed).length, 10);
assert.equal(assets.find(r => r.base === "VYRA").passed, false);
assert.equal(assets.find(r => r.base === "ORVEN").passed, true);

const events = data.teams.flatMap(t => t.marks.recent);
const priced = events.filter(e => e.state === "measured");
assert.equal(priced.length, 6);
assert.equal(events.filter(e => e.state === "missed").length, 1);
assert.equal(events.filter(e => e.state === "waiting").length, 1);
for (const [bp, wins, expected] of [[0, 4, 0.08], [20, 3, -0.12016], [50, 2, -0.4204]]) {
  const moves = priced.map(e => 100 * (e.bid / e.ask * (1 - bp / 10000) - 1));
  assert.equal(moves.filter(v => v > 0).length, wins);
  const mean = moves.reduce((a, b) => a + b, 0) / moves.length;
  assert.ok(Math.abs(mean - expected) < 1e-8);
}

// Without a valid example the renderer must stop before navigation, polling or drawing.
const fail = () => assert.fail("Unexpected activity on a broken offline example");
const invalid = [undefined, null, {}, {...data, trading: true}, {...data, research: false},
  {...data, state: "error"}, {...data, fresh_for: 0}, {...data, teams: []}, {...data, coins: 30}];
const hashes = ["", "#markets", "#teams", "#signals", "#overview", "#agents", "#checks", "#history"];
for (const hash of hashes) {
  for (const sample of invalid) {
    const context = {
      document: {documentElement: {hasAttribute: attr => attr === "data-pip-preview"}, getElementById: fail},
      location: {hash, replace: fail}, fetch: fail, setTimeout: fail, setInterval: fail
    };
    if (sample !== undefined) context.pipMarketExample = sample;
    renderer.runInNewContext(context, {timeout: 2000});
  }
}
console.log("OK · 31 assets, 324 checks, 3 cost settings, " +
  invalid.length * hashes.length + " invalid input and bookmark cases");
