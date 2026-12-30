(() => {
  'use strict';
  let frame = null;
  const inputEvents = ['keydown', 'pointerdown', 'pointermove'];
  function cancel() {
    if (frame === null) return;
    window.cancelAnimationFrame(frame);
    frame = null;
    for (const type of inputEvents) window.removeEventListener(type, sync, true);
  }
  window.addEventListener('pagehide', cancel);
  window.addEventListener('pageshow', event => {
    cancel();
    // A fully preserved page already has its controls, view and script state.
    if (event.persisted) return;
    // Form restoration can finish after pageshow. Refresh before paint or user input.
    frame = window.requestAnimationFrame(sync);
    for (const type of inputEvents) window.addEventListener(type, sync, true);
  });
  function sync() {
    cancel();
    const byId = id => document.getElementById(id);
    const refresh = (field, type) => field.dispatchEvent(new Event(type));
    if (byId('snapshot') && byId('sector') && byId('page')) {
      const page = byId('page');
      const requested = page.valueAsNumber;
      refresh(byId('sector'), 'change');
      if (Number.isSafeInteger(requested) && requested > 1) {
        page.value = String(Math.min(requested, Number(page.max)));
        refresh(page, 'change');
      }
    } else if (byId('packet') && byId('q')) {
      refresh(byId('q'), 'input');
    } else if (byId('inputs') && byId('delay') && byId('plot')) {
      refresh(byId('delay'), 'input');
    }
  }
})();
