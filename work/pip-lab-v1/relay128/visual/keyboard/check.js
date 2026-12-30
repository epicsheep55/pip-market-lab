// Inject into a disposable offline Study.html after its first render.
window.checkKeyboard = function checkKeyboard() {
  const failures = [];
  const check = (ok, message) => { if (!ok) failures.push(message); };
  const all = (selector, node = document) => [...node.querySelectorAll(selector)];
  const text = node => node?.textContent.trim().replace(/\s+/g, " ") || "";
  const exposed = node => node && !node.closest('[hidden],[inert],[aria-hidden="true"]')
    && node.getClientRects().length && getComputedStyle(node).visibility === "visible";
  const focus = (node, name) => {
    node.focus({preventScroll: true});
    check(exposed(node) && document.activeElement === node && node.tabIndex === 0,
      name + " is hidden, unfocusable or outside native tab order");
  };
  const previous = document.activeElement;
  const status = all('[role="status"]');
  const groups = Object.entries({source: 2, fee: 2, hold: 3}).map(([name, count]) => {
    const radios = all('input[type="radio"][name="' + name + '"]');
    const selected = radios.filter(r => r.checked);
    const field = radios[0]?.closest("fieldset");
    const labels = radios.map(r => [...r.labels].map(text).join(" ").trim());
    check(radios.length === count && selected.length === 1, name + " lacks choices or one selection");
    check(field && text(field.querySelector(":scope > legend")) &&
      radios.every(r => r.closest("fieldset") === field), name + " lacks a shared fieldset and legend");
    check(labels.every(Boolean) && new Set(labels).size === count, name + " lacks distinct labels");
    check(new Set(radios.map(r => r.value)).size === count, name + " lacks distinct values");
    return {name, radios, initial: selected[0]};
  });
  const disclosures = all("details").map(node => ({node, open: node.open}));
  const live = status[0];
  check(status.length === 1 && text(live) && exposed(live) && live.getAttribute("aria-live") !== "off",
    "expected one populated and exposed status");
  check(disclosures.length, "missing details");
  check(!all("[tabindex]").some(el => el.tabIndex > 0), "positive tabindex changes reading order");
  try {
    for (const {name, radios, initial} of groups) {
      if (!initial) continue;
      for (const radio of [...radios.filter(r => r !== initial), initial]) {
        const key = name + "=" + radio.value;
        focus(radio, key);
        const before = text(live);
        radio.click();
        check(radio.checked && radios.filter(r => r.checked).length === 1, key + " failed to select");
        check(groups.every(g => g.name === name || g.initial?.checked), key + " changed another group");
        check(document.activeElement === radio, key + " lost focus");
        check(live?.isConnected && exposed(live) && text(live) && text(live) !== before,
          key + " failed to update the existing status");
      }
    }
    for (const {node, open} of disclosures) {
      const summary = node.querySelector(":scope > summary");
      check(text(summary), "missing summary text");
      if (!summary) continue;
      focus(summary, "summary");
      summary.click();
      check(node.open !== open && document.activeElement === summary, "summary failed to toggle or lost focus");
      if (!node.open) summary.click();
      check(node.open, "summary failed to open details");
    }
    const tables = all("table");
    check(tables.length, "missing data table");
    for (const table of tables) {
      check(text(table.caption), "missing table caption");
      check(all("tr", table).some(row => row.cells.length > 1 &&
        [...row.cells].every(c => c.tagName === "TH" && text(c))), "missing column headers");
      check(all("tbody td", table).some(cell => text(cell)), "missing table data");
    }
  } catch (error) {
    failures.push(String(error));
  } finally {
    for (const {initial} of groups) if (initial && !initial.checked) initial.click();
    for (const {node, open} of disclosures) node.open = open;
    if (previous === document.body) document.activeElement?.blur();
    else previous?.focus({preventScroll: true});
  }
  return failures;
};
