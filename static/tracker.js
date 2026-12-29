(() => {
  'use strict';
  if (navigator.doNotTrack === '1' || navigator.globalPrivacyControl) return;
  const script = document.currentScript;
  const source = new URL(script.src);
  const site = source.searchParams.get('site') || script.dataset.site;
  if (!site) return;
  const visit = crypto.randomUUID();
  const ref = new URL(location.href).searchParams.get('ref') || '';
  const endpoint = new URL('/api/events', source).href;
  function send(kind, name = '', seconds = 0, project = '') {
    const body = JSON.stringify({ site, visit, ref, kind, project:project.slice(0,120), name: name.slice(0, 120), seconds: Math.min(300, Math.max(0, Math.round(seconds))), nonce: crypto.randomUUID() });
    fetch(endpoint, { method: 'POST', mode: 'cors', credentials: 'omit', headers: { 'Content-Type': 'text/plain' }, body, keepalive: true }).catch(() => {});
  }
  send('visit', document.title);
  const visible = new Set();
  const elapsed = new Map();
  const observer = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (entry.isIntersecting && entry.intersectionRatio >= 0.35) visible.add(entry.target);
      else visible.delete(entry.target);
    }
  }, { threshold: [0, 0.35] });
  function inspect() {
    document.querySelectorAll('[data-project], article, section[id]').forEach(element => {
      if (!element.dataset.radarObserved) {
        element.dataset.radarObserved = '1';
        observer.observe(element);
      }
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', inspect);
  else inspect();
  new MutationObserver(inspect).observe(document.documentElement, { childList: true, subtree: true });
  let active = 0;
  let engaged = false;
  let last = performance.now();
  function flush() {
    for (const [element, seconds] of elapsed) {
      if (seconds < 1) continue;
      const project = element.dataset.project || (element.matches('article') ? element.querySelector('h2,h3')?.textContent : null);
      const name = (project || element.dataset.section || element.id || '').trim();
      if (name) send(project ? 'attention' : 'section', name, seconds);
    }
    elapsed.clear();
  }
  setInterval(() => {
    const now = performance.now();
    const delta = Math.min((now - last) / 1000, 2);
    last = now;
    if (document.hidden) return;
    active += delta;
    for (const element of visible) elapsed.set(element, (elapsed.get(element) || 0) + delta);
    if (!engaged && active >= 10) { send('engaged'); engaged = true; }
  }, 1000);
  setInterval(flush, 15000);
  document.addEventListener('visibilitychange', () => { last = performance.now(); if (document.hidden) flush(); });
  window.addEventListener('pagehide', flush);
  document.addEventListener('click', event => {
    const anchor = event.target.closest('a,button[data-track]');
    if (!anchor) return;
    const href = anchor.getAttribute('href') || '';
    let kind = anchor.dataset.track;
    if (!kind) {
      if (/github\.com/i.test(href)) kind = 'github';
      else if (/linkedin\.com/i.test(href)) kind = 'linkedin';
      else if (/^mailto:/i.test(href)) kind = 'email';
      else if (/wa\.me|whatsapp/i.test(href)) kind = 'whatsapp';
      else if (/\.pdf($|\?)/i.test(href)) kind = 'cv';
      else if (anchor.closest('[data-project],article')) kind = 'demo';
    }
    const card = anchor.closest('[data-project],article');
    if (kind) send('click', kind, 0, card?.dataset.project || card?.querySelector('h2,h3')?.textContent?.trim() || '');
  }, { capture: true });
})();
