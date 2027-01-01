// Without JS, navigation and all dated sections remain in document order.
(() => {
  const header = document.querySelector('.mast');
  if (!header) return;
  const button = header.querySelector('button');
  const menu = header.querySelector('nav');
  const narrow = matchMedia('(max-width: 1023px)');
  function toggle(open) {
    button.setAttribute('aria-expanded', String(open));
    button.lastChild.textContent = open ? '閉じる' : 'メニュー';
  }
  button.addEventListener('click', () => toggle(button.getAttribute('aria-expanded') !== 'true'));
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && button.getAttribute('aria-expanded') === 'true') {
      toggle(false);
      button.focus();
    }
  });
  for (const type of ['click', 'focusin']) {
    document.addEventListener(type, e => {
      if (!header.contains(e.target)) toggle(false);
    });
  }
  narrow.addEventListener('change', () => {
    if (narrow.matches && menu.contains(document.activeElement)) button.focus();
    if (!narrow.matches && document.activeElement === button) menu.querySelector('a').focus();
    toggle(false);
  });
  button.hidden = false;

  if (!narrow.matches) {
    for (const group of document.querySelectorAll('.groups details')) group.open = true;
  }

  // Phrase segmentation may prefer a break after the hyphen in a season.
  // Leave the saved heading and its text nodes intact.
  const title = document.querySelector('.article > h1');
  if (title && !title.children.length && /20\d{2}-\d{2}/.test(title.textContent)) {
    document.body.classList.add('season-title');
  }

  // Keep saved articles untouched. Old stats tables contain short names as plain text.
  for (const el of document.querySelectorAll('.stats :is(.tm,.t3-team,.hm,.aw)')) {
    if (!el.hasAttribute('data-club')) el.dataset.club = el.textContent.trim();
  }

  // Mark only scrollable tables as keyboard stops.
  // Filter in JS: an unsupported :has() here would stop the date picker below.
  const wraps = [...document.querySelectorAll('.tablewrap, .tblwrap, .article div, .calendar-scroll')]
    .filter(el => el.matches('.tablewrap, .tblwrap, .calendar-scroll') || [...el.children].some(c => c.tagName === 'TABLE'));
  for (const wrap of wraps) {
    const table = wrap.querySelector('table, .calendar-days');
    if (!table) continue;
    const hint = wrap.previousElementSibling;
    function measure() {
      const wide = wrap.scrollWidth > wrap.clientWidth + 1;
      if (hint && hint.matches('.scroll-hint, .calendar-hint')) hint.hidden = !wide;
      if (wide) wrap.tabIndex = 0;
      else wrap.removeAttribute('tabindex');
      wrap.classList.toggle('more-right', wrap.scrollWidth - wrap.clientWidth - wrap.scrollLeft > 1);
    }
    const observer = new ResizeObserver(measure);
    observer.observe(wrap);
    observer.observe(table);
    wrap.addEventListener('scroll', measure, {passive: true});
    measure();
  }

  const browser = document.querySelector('.date-browser');
  if (!browser) return;
  const panels = [...browser.querySelectorAll('.date-panel')];
  const dates = [...browser.querySelectorAll('.date-chips a')];
  if (!panels.length) return;
  function selectDay(id) {
    const current = panels.find(p => p.id === id) || panels[0];
    for (const p of panels) p.hidden = p !== current;
    for (const a of dates) {
      if (a.hash === '#' + current.id) a.setAttribute('aria-current', 'date');
      else a.removeAttribute('aria-current');
    }
    return current;
  }
  for (const link of dates) link.addEventListener('click', e => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    const panel = selectDay(link.hash.slice(1));
    history.replaceState(null, '', link.hash);
    const picker = link.closest('details');
    if (picker) {
      picker.open = false;
      panel.focus({preventScroll: true});
      browser.scrollIntoView();
    }
  });
  const restore = () => selectDay(location.hash.slice(1) || browser.dataset.default);
  window.addEventListener('hashchange', restore);
  restore();
})();
