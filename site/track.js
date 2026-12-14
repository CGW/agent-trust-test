/* Visitor tracking for Vercel Web Analytics (custom events, included in the plan).
   Three events here, each with at most two properties (the plan's limit):
     "Arrived via"  {source, link}  — from utm_source + utm_content (or utm_medium) on the landing URL
     "Click"        {page, target}  — any button, link, card, grid tile or map dot
     "Time on page" {page, band}    — visible time, sent once when the visitor leaves or hides the tab
   Elsewhere: atlas.html sends "Play" {song, artist}, "Search" {query, picked}, "View" {view}, "Like" and
   "Removal requested"; the server (api/add.js via api/_track.js) sends "Artist added" / "Artist updated"
   {artist, songs} and "Add failed" {artist, reason}, which ad blockers can't drop.
   Plus one change to the automatic page view: when the landing URL carries a link code, that first page view is
   recorded under /via/<source>/<link>, so the code shows in the dashboard's Pages panel (see "Which link" below).
   No cookies, no personal data. Load on every page BEFORE the analytics script, so the page-view rule is in place
   when that script sends the first page view. The analytics script is a self-hosted copy of Vercel's at /p/a.js that
   sends page views to /va/view, which ad blockers matching /_vercel/insights let through; custom events still go to
   /_vercel/insights/event. Refresh the copy from /va/script.js now and then. */
(function () {
  window.va = window.va || function () { (window.vaq = window.vaq || []).push(arguments); };
  function send(name, data) { try { window.va('event', { name: name, data: data }); } catch (e) {} }

  var page = location.pathname.replace(/\.html$/, '') || '/';

  // ---- Which link brought them (free stand-in for the UTM panel) ----
  // e.g. ?utm_source=suno&utm_content=2 is recorded twice:
  //   1. custom event "Arrived via" {source: suno, link: 2}. An ad blocker can drop this.
  //   2. the landing page view is filed under /via/suno/2 instead of its own address, so the Pages panel shows
  //      the code. Page views get past ad blockers. A landing page other than the home page is added on the end:
  //      /via/suno/2/cards. Only that first page view changes; later pages are recorded as usual.
  var tag = null;
  try {
    var q = new URLSearchParams(location.search), src = q.get('utm_source');
    if (src) tag = { source: src.slice(0, 60), link: (q.get('utm_content') || q.get('utm_medium') || '-').slice(0, 60) };
    // No UTM tag: fall back to ?ref= (Product Hunt adds ?ref=producthunt to its outbound links), then to a
    // producthunt.com referrer, so launch traffic is filed as /via/producthunt/... either way.
    else if (q.get('ref')) tag = { source: q.get('ref').slice(0, 60), link: 'ref' };
    else if (/(^|\.)producthunt\.com$/i.test(new URL(document.referrer || 'about:blank').hostname)) tag = { source: 'producthunt', link: 'referrer' };
  } catch (e) {}
  if (tag) {
    var seg = function (s) { return s.slice(0, 40).replace(/[^A-Za-z0-9._~-]/g, '-'); }, renamed = false;
    window.va('beforeSend', function (ev) {
      try {
        if (!renamed && ev && ev.type === 'pageview') {
          renamed = true;
          var u = new URL(ev.url);
          u.pathname = '/via/' + seg(tag.source) + '/' + seg(tag.link) + (page === '/' ? '' : page);
          ev.url = u.href;
        }
      } catch (e) {}
      return ev;
    });
    send('Arrived via', tag);
  }

  // ---- Clicks ----
  var SEL = 'button,a,[role="button"],[data-track],.bigcard,.gcard,circle.d';
  var last = { label: '', t: 0 };
  function labelOf(el) {
    var t = el.getAttribute('data-track') || el.getAttribute('aria-label') || el.getAttribute('title');
    if (!t) { var ttl = el.querySelector && el.querySelector('title'); if (ttl) t = ttl.textContent; }
    if (!t) t = el.textContent;
    t = (t || '').replace(/\s+/g, ' ').trim();
    if (!t) t = el.id || el.tagName.toLowerCase();
    return t.slice(0, 80);
  }
  document.addEventListener('click', function (e) {
    var el = e.target && e.target.closest && e.target.closest(SEL);
    if (!el) return;
    var label = labelOf(el), now = Date.now();
    if (label === last.label && now - last.t < 400) return; // ignore double-fires
    last = { label: label, t: now };
    send('Click', { page: page, target: label });
  }, true);

  // ---- Time on page (visible time only) ----
  var shown = document.visibilityState === 'visible' ? Date.now() : 0, total = 0, sent = false;
  function band(s) {
    return s < 10 ? '0-10s' : s < 30 ? '10-30s' : s < 120 ? '30s-2m' : s < 300 ? '2-5m' : '5m+';
  }
  function flush() {
    if (shown) { total += Date.now() - shown; shown = 0; }
    if (sent) return;
    sent = true;
    send('Time on page', { page: page, band: band(total / 1000) });
  }
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'hidden') flush();
    else if (!shown) shown = Date.now();
  });
  window.addEventListener('pagehide', flush);
})();
