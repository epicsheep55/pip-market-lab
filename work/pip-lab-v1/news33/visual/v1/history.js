(() => {
  'use strict';
  window.addEventListener('pageshow', event => {
    // A fully preserved page already has its controls, view and script state.
    if (event.persisted) return;
    // Browser form restoration may finish after pageshow. Use the first paint.
    window.requestAnimationFrame(() => {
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
    });
  });
})();
