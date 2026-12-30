"use strict";

// Fictional, complete ballots. These examples illustrate the base tally only.
const agents = [
  ["Smart Money", "Several large buyers accumulated the token. No single buyer dominated the flow.", "The sample shows net selling by large holders."],
  ["Dev Check", "The example developer has a clean launch history, with no flagged sales."],
  ["Rug Filter", "The largest holder owns 6% of supply, below the 10% limit. The other contract checks pass.", "One holder owns 14% of the supply. The limit is 10%, so Rug Filter vetoes the vote."],
  ["X Sentiment", "Independent authors increased their activity, with few signs of automated posting.", "Only four independent authors contributed. This check needs at least ten."],
  ["Volume Flow", "Recent volume picked up and buyers outnumbered sellers."],
  ["Liq Hunter", "The pool has enough depth, locked liquidity and low estimated price impact."],
  ["TG Scanner", "The sample shows rising activity from independent Telegram authors.", "The sample has too few independent Telegram authors to support a yes vote."],
  ["Migration", "The token matches the completed launch and the new pool."],
  ["Size Calc", "The fictional position fits the size limit and available capacity."],
  ["Sniper", "The entry signal and the two-way quote passed their checks at the vote."],
  ["Exit Manager", "The example includes a return quote and meets the modeled cost limit at the vote."],
  ["Risk Gate", "The example market range is below 20%. The broader risk checks pass.", "The market moved through a 23% range in 24 hours. Risk Gate requires a range below 20%."]
];
const mandatory = [2, 11];
const scenarios = [[2], [11], [0, 3, 6], [3, 6]];
const $ = id => document.getElementById(id);
const choices = Array.from(document.querySelectorAll(".cases button"));
const votes = agents.map(([name], i) => {
  const button = document.createElement("button");
  button.textContent = name;
  if (mandatory.includes(i)) {
    const shield = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    shield.setAttribute("viewBox", "0 0 24 24");
    shield.setAttribute("aria-hidden", "true");
    shield.append(path("M12 2 4 5v6q0 7 8 11 8-4 8-11V5Z"));
    button.append(shield);
  }
  button.onclick = () => inspect(i);
  $("votes").append(button);
  return button;
});
let dissent, veto, yes;
function path(d) {
  const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
  p.setAttribute("d", d);
  return p;
}

// Each arc represents one vote. The outer marks are evenly spaced ticks.
function point(deg, r) {
  const a = deg * Math.PI / 180;
  return [130 + r * Math.sin(a), 130 - r * Math.cos(a)].join(" ");
}
function drawDial() {
  $("dial").replaceChildren();
  for (let i = 0; i < 72; i++) {
    const tick = path("M" + point(i * 5, i % 6 ? 122 : 117) + "L" + point(i * 5, 126));
    tick.setAttribute("class", "tick");
    $("dial").append(tick);
  }
  for (let i = 0; i < 12; i++) {
    const arc = path("M" + point(i * 30 + 1.6, 102) + "A102 102 0 0 1 " + point(i * 30 + 28.4, 102));
    arc.setAttribute("class", i < yes ? "ok" : "bad");
    $("dial").append(arc);
  }
}
function inspect(i) {
  const no = dissent.includes(i);
  votes.forEach((el, j) => el.setAttribute("aria-pressed", i === j));
  $("name").textContent = agents[i][0];
  $("power").hidden = !mandatory.includes(i);
  $("vote").className = "pill " + (no ? "bad" : "ok");
  $("vote").textContent = no ? "No" : "Yes";
  $("reason").textContent = agents[i][no ? 2 : 1];
}
function update() {
  const age = Number($("age").value);
  const stale = age > 60;
  const blocked = veto !== undefined || yes < 10;
  const state = blocked ? "Blocked" : stale ? "Quote expired" : "Checks passed";
  $("quote").className = stale ? "warn" : "ok";
  $("ageText").textContent = (stale ? "Stale" : "Fresh") + " · " + age + "s";
  $("age").setAttribute("aria-valuetext", age + " seconds, " + (stale ? "stale" : "fresh"));
  $("result").className = "pill " + (blocked ? "bad" : stale ? "warn" : "ok");
  $("result").textContent = state;
  $("compact").className = $("result").className;
  $("compact").textContent = state;
  $("execution").textContent = blocked ? "The ballot failed. This demo never places orders."
    : stale ? "The ballot passed, but the quotes need a fresh review."
    : "A passing vote cannot authorize an order.";
  $("announcement").textContent = [yes + " yes votes", $("mandatory").textContent, state, "Execution disabled."].join(". ");
}
function select(i) {
  choices.forEach((el, j) => el.setAttribute("aria-pressed", i === j));
  dissent = scenarios[i];
  veto = mandatory.find(j => dissent.includes(j));
  yes = 12 - dissent.length;
  $("count").textContent = yes;
  $("yes").textContent = yes + " yes";
  $("no").textContent = dissent.length + " no";
  votes.forEach((el, j) => {
    const no = dissent.includes(j);
    el.className = no ? "bad" : "ok";
    el.setAttribute("aria-label", agents[j][0] + (no ? ", no" : ", yes") + (mandatory.includes(j) ? ", veto power" : ""));
  });
  $("tally").className = yes >= 10 ? "ok" : "bad";
  $("threshold").textContent = yes + " of 12 voted yes. At least 10 are required.";
  $("veto").className = veto === undefined ? "ok" : "bad";
  $("mandatory").textContent = veto === undefined ? "Rug Filter and Risk Gate both voted yes."
    : agents[veto][0] + " voted no. Both risk agents must vote yes.";
  drawDial();
  inspect(veto ?? (yes < 10 ? dissent[0] : 11));
  update();
}
choices.forEach((el, i) => { el.onclick = () => select(i); });
$("age").oninput = update;
select(0);
$("demo").hidden = false;
