// Worker of tulbar.com (until Dec 2026: uiproject.kz). It runs first for every request (wrangler.jsonc, run_worker_first: true):
//  1. one canonical address: www.tulbar.com and plain http go to https://tulbar.com with a 301, path and query kept;
//  2. uiproject.kz still shows the site while OLD_SITE is "keep"; with "redirect" it goes to tulbar.com with a 301, except the
//     editor, which stays reachable for recovery copies kept under the old address (worker/routing.js, cad/app/moved.js);
//  3. addresses of the former WordPress site answer 410 Gone (that content has no replacement here);
//  4. /api/feedback is answered here; everything else is a static file from the assets binding;
//  5. the editor itself (/cad/app/) is kept out of search results, so /cad/ stays the page people find.
import { handleFeedback, json } from './feedback.js';
import { route, movedScriptIsOff } from './routing.js';

const gone = () => new Response('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="robots" content="noindex"><title>Page removed | Tulbar</title></head>' +
  '<body><h1>This page was removed</h1><p>The former content of this address is no longer available. <a href="https://tulbar.com/">Tulbar</a> now offers engineering tools such as <a href="https://tulbar.com/cad/">TulCAD</a>, a free DWG and DXF editor.</p></body></html>',
  { status: 410, headers: { 'content-type': 'text/html; charset=utf-8', 'x-robots-tag': 'noindex', 'cache-control': 'public, max-age=3600' } });

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    const moved = env.OLD_SITE === 'redirect';
    const r = route(url, moved);
    if (r && r.redirect) return new Response(null, { status: 301, headers: { location: r.redirect, 'cache-control': 'public, max-age=3600' } });
    if (r && r.gone) return gone();
    try {
      if (url.pathname === '/api/feedback' || url.pathname.startsWith('/api/feedback/')) return await handleFeedback(req, env, url);
    } catch (e) {
      console.error('feedback', e && e.stack || e);
      return json({ error: 'Something went wrong on the server. Please try again.' }, 500);
    }
    if (url.pathname.startsWith('/api/')) return json({ error: 'Not found.' }, 404);
    if (movedScriptIsOff(url, moved)) return new Response('/* nothing to do at this address */\n', { headers: { 'content-type': 'text/javascript; charset=utf-8', 'cache-control': 'no-cache', 'x-content-type-options': 'nosniff', 'x-robots-tag': 'noindex' } });
    const res = await env.ASSETS.fetch(req);
    // the assets binding answers /cad, /index.html, /cad/about.html with a temporary 307: make them permanent
    if (res.status === 307 && res.headers.get('location')) return new Response(null, { status: 301, headers: { location: res.headers.get('location'), 'cache-control': 'public, max-age=86400' } });
    if (url.pathname.startsWith('/cad/app/') && !res.headers.has('x-robots-tag')) {
      const out = new Response(res.body, res);
      out.headers.set('x-robots-tag', 'noindex');
      return out;
    }
    return res;
  },
};
