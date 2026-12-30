// Run in the rendered study, once per viewport and interaction state.
window.checkViewport = function checkViewport() {
  "use strict";
  const root = document.documentElement;
  const width = root.clientWidth, height = root.clientHeight;
  const failures = [], seen = new Set(), targets = [], cache = new Map();
  const style = e => {
    if (!cache.has(e)) cache.set(e, getComputedStyle(e));
    return cache.get(e);
  };
  function name(e) {
    if (e.id) return "#" + e.id;
    const radio = e.control || e;
    if (radio.type === "radio") return radio.name + "=" + radio.value;
    return e.localName + " " + e.textContent.trim().replace(/\s+/g, " ").slice(0, 42);
  }
  function fail(code, target, detail) {
    const key = JSON.stringify([code, target, detail]);
    if (!seen.has(key)) failures.push({width, code, target, detail});
    seen.add(key);
  }
  const rects = e => Array.from(e.getClientRects()).filter(r => r.width && r.height);
  const visible = e => rects(e).length && (e.checkVisibility
    ? e.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})
    : style(e).visibility === "visible" && +style(e).opacity > 0);
  const outside = (start, end, low, high) => start < low - 1 || end > high + 1;
  const dimensions = r => [Math.round(r.width), Math.round(r.height)];

  if (!width || !height) fail("empty-viewport", "document", [width, height]);
  const full = Math.max(root.scrollWidth, document.body.scrollWidth);
  if (full > width + 1) fail("horizontal-overflow", "document", full);
  const summary = document.querySelector("details > summary");
  if (!summary || !visible(summary)) fail("missing", "visible details > summary", null);
  if (!document.querySelector("table")) fail("missing", "table", null);

  // Vertical scrolling of the document is normal. A wide table may scroll locally.
  function checkBounds(r, parent, target, isText) {
    let scrollableX = false;
    for (let p = parent; p && p !== root; p = p.parentElement) {
      const s = style(p);
      if (s.display === "inline" || s.display === "contents") continue;
      const x = s.overflowX, y = s.overflowY;
      if (x === "visible" && y === "visible") continue;
      const box = p.getBoundingClientRect();
      const left = box.left + p.clientLeft, top = box.top + p.clientTop;
      if (isText && /^(auto|scroll)$/.test(x) && p.scrollWidth > p.clientWidth) {
        scrollableX = true;
      }
      if (!scrollableX && x !== "visible" && outside(r.left, r.right, left, left + p.clientWidth))
        fail("clipped-x", target, name(p));
      if (/^(hidden|clip)$/.test(y) && outside(r.top, r.bottom, top, top + p.clientHeight))
        fail("clipped-y", target, name(p));
    }
    if (!scrollableX && outside(r.left, r.right, 0, width))
      fail("offscreen-x", target, [Math.round(r.left), Math.round(r.right)]);
  }

  function addTarget(e, radio) {
    const target = name(e), boxes = rects(e);
    if (!visible(e)) {
      if (radio) fail("hidden-label", target, null);
      return;
    }
    if (radio && !boxes.some(r => r.width >= 44 && r.height >= 44))
      fail("small-target", target, boxes.map(dimensions));
    if (radio && !e.innerText.trim()) fail("empty-label", target, null);
    if (style(e).pointerEvents === "none") fail("unclickable", target, null);
    for (const r of boxes) {
      checkBounds(r, e.parentElement, target, false);
      for (const other of targets) {
        const b = other.r;
        if (other.e !== e && Math.min(b.right, r.right) - Math.max(b.left, r.left) > 1 &&
            Math.min(b.bottom, r.bottom) - Math.max(b.top, r.top) > 1)
          fail("overlap", target, name(other.e));
      }
      targets.push({e, r});
      const x = r.left + r.width / 2, y = r.top + r.height / 2;
      if (x < 0 || x >= width || y < 0 || y >= height) continue;
      const hit = document.elementFromPoint(x, y);
      if (!e.contains(hit) && (!radio || hit !== radio))
        fail("covered", target, hit ? name(hit) : null);
    }
  }
  for (const group of ["source", "fee", "hold"]) {
    const inputs = document.querySelectorAll('input[type="radio"][name="' + group + '"]');
    if (inputs.length < 2) fail("missing-options", group, inputs.length);
    for (const input of inputs) {
      if (!input.labels.length) fail("missing-label", name(input), null);
      for (const label of input.labels) addTarget(label, input);
    }
  }
  for (const e of document.querySelectorAll("summary,button,a[href],select,textarea,input:not([type=radio]):not([type=hidden])"))
    addTarget(e, null);

  // Measure each line of actual text. The element box can fit while its text is cut off.
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  for (let node; (node = walker.nextNode());) {
    const e = node.parentElement;
    if (!node.data.trim() || !visible(e) || e.closest("svg,script,style,template")) continue;
    if (e.closest('[hidden]')) continue;
    const control = e.closest("label,summary,button,select,textarea");
    const target = name(e), minimum = control ? 14 : 12;
    const size = parseFloat(style(e).fontSize);
    if (size < minimum) fail("small-text", target, {size, minimum});
    range.selectNodeContents(node);
    for (const r of rects(range)) {
      checkBounds(r, e, target, true);
      if (control && style(control).display !== "inline") {
        const box = control.getBoundingClientRect();
        if (outside(r.left, r.right, box.left, box.right) || outside(r.top, r.bottom, box.top, box.bottom))
          fail("text-outside-control", target, name(control));
      }
    }
  }
  return failures;
};
